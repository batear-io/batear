/*
 * harmonic_detector.c — drone classifier on persistent tones + alarm hysteresis
 *
 * 1. Convert the PSD to dB and subtract the local mean (~400 Hz wide), which
 *    removes wind rumble and other broadband noise but keeps narrow tones.
 * 2. Keep only tones present in three frames in a row, take the strongest one
 *    in each of 16 bands, and average over ~3 s. Rotors hold their tones;
 *    voices, animals and knocks mostly do not.
 *    Also count them, and rate how well they fit one harmonic series.
 * 3. Score the result with a small neural network, smooth, apply hysteresis.
 *
 * The network was trained to raise the alarm for 8 % of everyday sounds it
 * has not heard before; its output is shifted to put that point at HD_SCORE_ON.
 *
 * Keep in step with features() and scores() in training/train_detector.py.
 */

#include "harmonic_detector.h"

#include <math.h>
#include <string.h>

#include "drone_model.h"

#if DM_INPUTS != HD_INPUTS || DM_INPUTS != DM_BANDS + 2 + DM_WIDE
#error "drone_model.h does not match harmonic_detector.h"
#endif

#define HALF_WIDTH      25      /* local mean spans 2*25+1 bins = ~400 Hz */
#define LEVEL_MIN_DB    (-6.f)
#define LEVEL_MAX_DB    15.f
#define SCORE_LIMIT     6.f
#define SCORE_ALPHA     0.16f

/* Tones that never move (fans, transformers, electrical interference) are
 * learned per bin and subtracted. A machine is in the same bin all the time,
 * while the pitch of rotors wanders, so what is tracked is not the mean but the
 * level exceeded STEADY_SHARE of the time: near zero for a hovering drone.
 * Learning is fast during warm-up, so that hum present at power-on never
 * alarms, and slow during an alarm, so that a drone in flight is not learned,
 * but a machine that raised a false alarm is within minutes. */
#ifndef STEADY_SHARE
#define STEADY_SHARE        0.65f
#endif
#ifndef STEP_DB
#define STEP_DB             0.10f   /* per frame; rises by (1 - STEADY_SHARE) of it */
#endif
#ifndef STEP_ALARM_DB
#define STEP_ALARM_DB       0.03f
#endif
#ifndef STEP_WARMUP_DB
#define STEP_WARMUP_DB      0.60f
#endif

/* Harmonic comb search, for the network and to report f0. */
#define N_HARM          8
#define F0_MIN_HZ       150.f
#define F0_MAX_HZ       900.f

static float s_db[HD_PSD_BINS];
static float s_level[HD_PSD_BINS];
static float s_wide[3][HD_PSD_BINS];    /* level spread by +-1 bin, last 3 frames */
static int   s_cur;
static float s_steady[HD_PSD_BINS];     /* learned level of unmoving tones */
static int   s_learned;                 /* frames learned, capped at HD_WARMUP_FRAMES */

static void whiten(const float *psd)
{
    for (int k = 0; k < HD_PSD_BINS; k++) {
        s_db[k] = 10.f * log10f(psd[k] + 1e-14f);
    }

    float sum = 0.f;    /* float: the ESP32-S3 FPU has no double support */
    int lo = 0, hi = 0;     /* window is [lo, hi) */
    for (int k = 0; k < HD_PSD_BINS; k++) {
        while (hi < HD_PSD_BINS && hi <= k + HALF_WIDTH) {
            sum += s_db[hi++];
        }
        while (lo < k - HALF_WIDTH) {
            sum -= s_db[lo++];
        }
        const float v = s_db[k] - sum / (float)(hi - lo);
        s_level[k] = fminf(fmaxf(v, LEVEL_MIN_DB), LEVEL_MAX_DB);
    }
}

static void subtract_steady(float step)
{
    if (s_learned < HD_WARMUP_FRAMES) {
        s_learned++;
        step = STEP_WARMUP_DB;
    }
    for (int k = 0; k < HD_PSD_BINS; k++) {
        const float v = s_level[k];
        s_level[k] = v - fmaxf(s_steady[k], 0.f);
        s_steady[k] += (v > s_steady[k]) ? step * (1.f - STEADY_SHARE) : -step * STEADY_SHARE;
    }
}

static void spread(float *wide)
{
    for (int k = 0; k < HD_PSD_BINS; k++) {
        const float below = s_level[(k > 0) ? k - 1 : 0];
        const float above = s_level[(k + 1 < HD_PSD_BINS) ? k + 1 : k];
        wide[k] = fmaxf(s_level[k], fmaxf(below, above));
    }
}

/** Strength of a tone in bin k that was also there in the last two frames. */
static float lasting(int k, const float *prev1, const float *prev2)
{
    return fminf(s_level[k], fminf(prev1[k], prev2[k]));
}

static int count_tones(int from, int to, const float *prev1, const float *prev2)
{
    int n = 0;
    for (int k = from; k < to; k++) {
        n += lasting(k, prev1, prev2) > 4.f;
    }
    return n;
}

static void extract(float *in, const float *prev1, const float *prev2, float comb)
{
    for (int b = 0; b < DM_BANDS; b++) {
        float m = LEVEL_MIN_DB;
        for (int k = DM_EDGES[b]; k < DM_EDGES[b + 1]; k++) {
            m = fmaxf(m, lasting(k, prev1, prev2));
        }
        in[b] = m;
    }
    in += DM_BANDS;
    *in++ = (float)count_tones(20, 900, prev1, prev2) / 10.f;
    *in++ = comb;
    for (int b = 0; b < DM_WIDE; b++) {
        const int from = DM_WIDE_EDGES[b], to = DM_WIDE_EDGES[b + 1];
        *in++ = 50.f * (float)count_tones(from, to, prev1, prev2) / (float)(to - from);
    }
}

static float classify(const HarmonicDetector *d)
{
    float in[DM_INPUTS];
    for (int i = 0; i < DM_INPUTS; i++) {
        float sum = 0.f;
        for (int t = 0; t < d->frames; t++) {
            sum += d->history[t][i];
        }
        in[i] = sum / (float)d->frames;
    }

    float out = DM_B2;
    for (int j = 0; j < DM_HIDDEN; j++) {
        float v = DM_B1[j];
        for (int i = 0; i < DM_INPUTS; i++) {
            v += DM_W1[j * DM_INPUTS + i] * in[i];
        }
        out += DM_W2[j] * fmaxf(v, 0.f);
    }
    return fminf(fmaxf(out, -SCORE_LIMIT), SCORE_LIMIT);
}

/** Fundamental whose 8 harmonics stand out most from the gaps between them,
 *  and by how much on average (dB). */
static float find_f0(const float *wide, float *comb)
{
    float best = 0.f, f0 = 0.f;

    /* Searched in half-bin steps: f0 = m * HD_BIN_HZ / 2. */
    const int m0 = (int)ceilf(2.f * F0_MIN_HZ / HD_BIN_HZ);
    const int m1 = (int)floorf(2.f * F0_MAX_HZ / HD_BIN_HZ);
    for (int m = m0; m <= m1; m++) {
        float acc = 0.f;
        for (int h = 1; h <= N_HARM; h++) {
            /* The last gap is taken below the harmonic to stay under Nyquist. */
            const int gap = (h < N_HARM) ? 2 * h + 1 : 2 * h - 1;
            acc += wide[(m * h + 1) / 2] - wide[(m * gap + 2) / 4];
        }
        if (acc > best) {
            best = acc;
            f0   = (float)m * HD_BIN_HZ * 0.5f;
        }
    }
    *comb = best / (float)N_HARM;
    return f0;
}

HarmonicTransition harmonic_detector_process(HarmonicDetector *d, const float *psd, bool silent)
{
    if (d->frames == 0) {
        memset(s_wide, 0, sizeof(s_wide));
        memset(s_steady, 0, sizeof(s_steady));
        s_learned = 0;
        d->score = -SCORE_LIMIT;
    }

    if (silent) {
        memset(s_level, 0, sizeof(s_level));
    } else {
        whiten(psd);
        subtract_steady(d->alarm ? STEP_ALARM_DB : STEP_DB);
    }
    const float *prev1 = s_wide[(s_cur + 2) % 3];
    const float *prev2 = s_wide[(s_cur + 1) % 3];
    spread(s_wide[s_cur]);
    float comb;
    d->f0_hz = find_f0(s_wide[s_cur], &comb);
    extract(d->history[d->next], prev1, prev2, comb);
    s_cur    = (s_cur + 1) % 3;
    d->next  = (d->next + 1) % HD_WINDOW;
    if (d->frames < HD_WINDOW) {
        d->frames++;
    }

    d->score += SCORE_ALPHA * (classify(d) - d->score);

    if (!d->alarm) {
        if (d->score >= HD_SCORE_ON && s_learned >= HD_WARMUP_FRAMES) {
            d->alarm        = true;
            d->below_frames = 0;
            return HD_ALARM;
        }
        return HD_NO_CHANGE;
    }

    d->below_frames = (d->score < HD_SCORE_OFF) ? d->below_frames + 1 : 0;
    if (d->below_frames >= HD_CLEAR_FRAMES) {
        d->alarm = false;
        return HD_CLEAR;
    }
    return HD_NO_CHANGE;
}

float harmonic_detector_confidence(const HarmonicDetector *d)
{
    return 1.f / (1.f + expf(-d->score));
}
