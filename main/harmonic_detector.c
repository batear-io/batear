/*
 * harmonic_detector.c: drone score from spectrum_net.c, alarm hysteresis, and
 * the fundamental that is reported with an alarm.
 *
 * The network reads the spectrum itself (see spectrum_net.h). Its output is
 * shifted so that HD_SCORE_ON is the chosen trade-off between missed drones
 * and false alarms.
 */

#include "harmonic_detector.h"

#include <math.h>
#include <string.h>

#define HALF_WIDTH      25      /* local mean spans 2*25+1 bins = ~400 Hz */
#define LEVEL_MIN_DB    (-6.f)
#define LEVEL_MAX_DB    15.f
#define SCORE_LIMIT     6.f

#define N_HARM          8
#define F0_MIN_HZ       150.f
#define F0_MAX_HZ       900.f

_Static_assert(3 * HD_PSD_BINS <= SN_WORK_FLOATS, "the f0 search borrows the network's work buffer");

static void whiten(const float *psd, float *db, float *level)
{
    for (int k = 0; k < HD_PSD_BINS; k++) {
        db[k] = 10.f * log10f(psd[k] + 1e-14f);
    }

    float sum = 0.f;    /* float: the ESP32-S3 FPU has no double support */
    int lo = 0, hi = 0;     /* window is [lo, hi) */
    for (int k = 0; k < HD_PSD_BINS; k++) {
        while (hi < HD_PSD_BINS && hi <= k + HALF_WIDTH) {
            sum += db[hi++];
        }
        while (lo < k - HALF_WIDTH) {
            sum -= db[lo++];
        }
        const float v = db[k] - sum / (float)(hi - lo);
        level[k] = fminf(fmaxf(v, LEVEL_MIN_DB), LEVEL_MAX_DB);
    }
}

static void spread(const float *level, float *wide)
{
    for (int k = 0; k < HD_PSD_BINS; k++) {
        const float below = level[(k > 0) ? k - 1 : 0];
        const float above = level[(k + 1 < HD_PSD_BINS) ? k + 1 : k];
        wide[k] = fmaxf(level[k], fmaxf(below, above));
    }
}

/** Fundamental whose 8 harmonics stand out most from the gaps between them. Only reported, not used to decide. */
static float find_f0(const float *wide)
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
    return f0;
}

HarmonicTransition harmonic_detector_process(HarmonicDetector *d, const float *psd, bool silent)
{
    d->score = -SCORE_LIMIT;
    if (spectrum_net_process(&d->net, silent ? NULL : psd)) {
        d->score = fminf(fmaxf(d->net.score, -SCORE_LIMIT), SCORE_LIMIT);
    }

    d->f0_hz = 0.f;
    if (!silent && d->score > HD_SCORE_OFF) {   /* only needed around an alarm */
        float *db = spectrum_net_work(), *level = db + HD_PSD_BINS, *wide = level + HD_PSD_BINS;
        whiten(psd, db, level);
        spread(level, wide);    /* +-1 bin */
        d->f0_hz = find_f0(wide);
    }

    if (!d->alarm) {
        if (d->score >= HD_SCORE_ON) {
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
