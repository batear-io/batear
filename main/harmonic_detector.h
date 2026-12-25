/*
 * harmonic_detector.h — rotor harmonic-comb score + alarm hysteresis
 *
 * Pure C with no ESP-IDF dependencies, so it also builds on the host
 * (test/host/test_harmonic_detector.c, test/host/replay_dataset.py).
 */
#pragma once

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

#define HD_SAMPLE_RATE_HZ   16000
#define HD_FFT_SIZE         2048
#define HD_PSD_BINS         ((HD_FFT_SIZE / 2) + 1)
#define HD_BIN_HZ           ((float)HD_SAMPLE_RATE_HZ / (float)HD_FFT_SIZE)

/* Smoothed score (dB) that raises / clears the alarm. */
#ifndef HD_SCORE_ON
#define HD_SCORE_ON         7.0f
#endif
#ifndef HD_SCORE_OFF
#define HD_SCORE_OFF        6.3f
#endif
/* Per-frame smoothing: 128 ms frames, 1.5 s time constant. */
#define HD_EMA_ALPHA        0.0818f
/* Consecutive frames below HD_SCORE_OFF needed to clear (~1 s). */
#define HD_CLEAR_FRAMES     8

typedef struct {
    float score;    /* mean comb contrast over 8 harmonics, dB */
    float f0_hz;    /* best fundamental candidate */
} HarmonicScore;

typedef struct {
    float score_ema;
    int   below_frames;
    bool  alarm;
} HarmonicDetector;

typedef enum {
    HD_NO_CHANGE = 0,
    HD_ALARM,
    HD_CLEAR,
} HarmonicTransition;

/**
 * Score one linear-power spectrum of HD_PSD_BINS bins (absolute scale is
 * irrelevant). Uses static work buffers: call from one task only.
 */
HarmonicScore harmonic_score(const float *psd);

/** Feed one frame score (0 for a silent frame); returns the alarm transition. */
HarmonicTransition harmonic_detector_update(HarmonicDetector *d, float score);

/** Smoothed score mapped to 0..1 for telemetry. */
float harmonic_detector_confidence(const HarmonicDetector *d);

#ifdef __cplusplus
}
#endif
