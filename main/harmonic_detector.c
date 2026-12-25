/*
 * harmonic_detector.c — rotor harmonic-comb score + alarm hysteresis
 *
 * 1. Convert the PSD to dB and subtract the local mean (~400 Hz wide), which
 *    removes wind rumble and other broadband noise but keeps narrow tones.
 * 2. For each candidate f0, average the level at f0 x 1..8 minus the level
 *    halfway between harmonics. Broad humps cancel out; a comb does not.
 * 3. Smooth the best score over time and apply hysteresis.
 */

#include "harmonic_detector.h"

#include <math.h>

#define N_HARM          8
#define F0_MIN_HZ       150.f
#define F0_MAX_HZ       900.f
#define HALF_WIDTH      25      /* local mean spans 2*25+1 bins = ~400 Hz */
#define LEVEL_MIN_DB    (-6.f)
#define LEVEL_MAX_DB    15.f    /* stop one strong tone from faking a comb */

static float s_db[HD_PSD_BINS];
static float s_level[HD_PSD_BINS];

static float peak3(int k)
{
    float m = s_level[k];
    if (k > 0 && s_level[k - 1] > m) {
        m = s_level[k - 1];
    }
    if (k + 1 < HD_PSD_BINS && s_level[k + 1] > m) {
        m = s_level[k + 1];
    }
    return m;
}

static void whiten(const float *psd)
{
    for (int k = 0; k < HD_PSD_BINS; k++) {
        s_db[k] = 10.f * log10f(psd[k] + 1e-14f);
    }

    double sum = 0.0;
    int lo = 0, hi = 0;     /* window is [lo, hi) */
    for (int k = 0; k < HD_PSD_BINS; k++) {
        while (hi < HD_PSD_BINS && hi <= k + HALF_WIDTH) {
            sum += (double)s_db[hi++];
        }
        while (lo < k - HALF_WIDTH) {
            sum -= (double)s_db[lo++];
        }
        const float v = s_db[k] - (float)(sum / (double)(hi - lo));
        s_level[k] = fminf(fmaxf(v, LEVEL_MIN_DB), LEVEL_MAX_DB);
    }
}

HarmonicScore harmonic_score(const float *psd)
{
    HarmonicScore best = { .score = 0.f, .f0_hz = 0.f };

    whiten(psd);

    /* f0 is searched in half-bin steps: f0 = m * HD_BIN_HZ / 2. */
    const int m0 = (int)ceilf(2.f * F0_MIN_HZ / HD_BIN_HZ);
    const int m1 = (int)floorf(2.f * F0_MAX_HZ / HD_BIN_HZ);
    for (int m = m0; m <= m1; m++) {
        float acc = 0.f;
        for (int h = 1; h <= N_HARM; h++) {
            /* The last gap is taken below the harmonic to stay under Nyquist. */
            const int gap = (h < N_HARM) ? 2 * h + 1 : 2 * h - 1;
            acc += peak3((m * h + 1) / 2) - peak3((m * gap + 2) / 4);
        }
        acc /= (float)N_HARM;
        if (acc > best.score) {
            best.score = acc;
            best.f0_hz = (float)m * HD_BIN_HZ * 0.5f;
        }
    }
    return best;
}

HarmonicTransition harmonic_detector_update(HarmonicDetector *d, float score)
{
    d->score_ema += HD_EMA_ALPHA * (score - d->score_ema);

    if (!d->alarm) {
        if (d->score_ema >= HD_SCORE_ON) {
            d->alarm        = true;
            d->below_frames = 0;
            return HD_ALARM;
        }
        return HD_NO_CHANGE;
    }

    d->below_frames = (d->score_ema < HD_SCORE_OFF) ? d->below_frames + 1 : 0;
    if (d->below_frames >= HD_CLEAR_FRAMES) {
        d->alarm = false;
        return HD_CLEAR;
    }
    return HD_NO_CHANGE;
}

float harmonic_detector_confidence(const HarmonicDetector *d)
{
    return fminf(fmaxf(d->score_ema / LEVEL_MAX_DB, 0.f), 1.f);
}
