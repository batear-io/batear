/*
 * audio_processor.h — ESP-DSP FFT pipeline (scoring is in harmonic_detector.h)
 *
 * 16 kHz, 2048-point complex FFT (interleaved fc32), Hanning window,
 * 7.8125 Hz/bin. Buffers in .c are 16-byte aligned for SIMD (ESP32-S3).
 */
#pragma once

#include <stdint.h>

#include "esp_err.h"
#include "harmonic_detector.h"

#ifdef __cplusplus
extern "C" {
#endif

#define AUDIO_PROC_SAMPLE_RATE_HZ   HD_SAMPLE_RATE_HZ
#define AUDIO_PROC_FFT_SIZE         HD_FFT_SIZE

/** One-sided PSD length: bins 0 .. Nyquist (inclusive). */
#define AUDIO_PROC_PSD_BINS         HD_PSD_BINS

esp_err_t audio_processor_init(void);
void      audio_processor_deinit(void);

/** Hann window: w[n] = 0.5 * (1 - cos(2*pi*n/(N-1))). Built at init. */
const float *audio_processor_window(void);

/**
 * Fill FFT input: for i in [0, N), fft[2*i]=pcm[i]*scale*window[i], fft[2*i+1]=0.
 * pcm is 32-bit I2S mono (typical Q31-style); scale matches legacy /2147483648.f.
 * Returns RMS of windowed samples (same domain as before FFT).
 */
float audio_processor_prepare_fft_input(float *fft_io /* [2*AUDIO_PROC_FFT_SIZE], aligned */,
                                        const int32_t *pcm, int n_samples);

/** Forward FFT + bit-reverse; fft_io is interleaved complex length AUDIO_PROC_FFT_SIZE. */
esp_err_t audio_processor_fft_forward(float *fft_io);

/**
 * Magnitude-squared spectrum for bins 0 .. N/2 (writes AUDIO_PROC_PSD_BINS floats).
 * Call after audio_processor_fft_forward().
 */
void audio_processor_psd_from_fft(const float *fft_complex, float *psd_out);

/**
 * Full chain: prepare (if pcm non-NULL) + FFT + PSD into internal buffer.
 * If pcm is NULL, expects fft_io already filled (e.g. unit test).
 */
esp_err_t audio_processor_compute_psd(float *fft_work, const int32_t *pcm, int n_samples);

const float *audio_processor_last_psd(void);
float        audio_processor_last_rms(void);

#ifdef __cplusplus
}
#endif
