/*
 * harmonic_detector.h — drone score + alarm hysteresis
 *
 * Pure C with no ESP-IDF dependencies, so it also builds on the host
 * (test/host/test_harmonic_detector.c, test/host/replay_dataset.py).
 * Weights are in spectrum_model.h, generated in training/.
 */
#pragma once

#include <stdbool.h>

#include "spectrum_net.h"

#ifdef __cplusplus
extern "C" {
#endif

#define HD_SAMPLE_RATE_HZ   16000
#define HD_FFT_SIZE         2048
#define HD_PSD_BINS         ((HD_FFT_SIZE / 2) + 1)
#define HD_BIN_HZ           ((float)HD_SAMPLE_RATE_HZ / (float)HD_FFT_SIZE)

/* Smoothed score that raises / clears the alarm. Range -6..6, 0 = undecided. */
#ifndef HD_SCORE_ON
#define HD_SCORE_ON         0.5f
#endif
#ifndef HD_SCORE_OFF
#define HD_SCORE_OFF        (-0.5f)
#endif
/* Consecutive 128 ms frames below HD_SCORE_OFF needed to clear (~1 s). */
#define HD_CLEAR_FRAMES     8

typedef struct {
    float score;            /* smoothed network output */
    float f0_hz;            /* best harmonic fundamental, 0 when quiet or no drone */
    int   below_frames;
    bool  alarm;
    SpectrumNet net;
} HarmonicDetector;

typedef enum {
    HD_NO_CHANGE = 0,
    HD_ALARM,
    HD_CLEAR,
} HarmonicTransition;

/**
 * Process one linear-power spectrum of HD_PSD_BINS bins (absolute scale is
 * irrelevant); returns the alarm transition. Set `silent` when the frame is
 * below the RMS gate. Zero-initialise the detector. Uses static work buffers:
 * one detector, one task.
 */
HarmonicTransition harmonic_detector_process(HarmonicDetector *d, const float *psd, bool silent);

/** Score mapped to 0..1 for telemetry (0.5 = undecided). */
float harmonic_detector_confidence(const HarmonicDetector *d);

#ifdef __cplusplus
}
#endif
