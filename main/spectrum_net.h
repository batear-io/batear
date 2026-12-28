/*
 * spectrum_net.h: drone detector that reads the spectrum directly.
 *
 * Input: power spectrum of one 2048-sample frame at 16 kHz (128 ms, no
 * overlap, Hann window). Each frame passes a small convolutional network over
 * frequency; a second stage looks at the last five seconds. All in float with
 * 8-bit weights. No heap, no ESP-IDF: the host tests build the same file.
 */
#pragma once

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

#define SN_BINS     800     /* spectrum lines used, from line 8 (62.5 Hz to 6.3 kHz) */
#define SN_FRAMES   3       /* this frame and the two before */
#define SN_FEATURES 48
#define SN_NEAR     5       /* first look over time: 5 frames */
#define SN_FAR      9       /* second look: 5 frames, 2 apart */
#define SN_STEPS    25      /* steps summarised per score: 5 s of sound in all */
#define SN_SMOOTH   16      /* scores averaged before the threshold (~2 s) */

#define SN_WORK_FLOATS 4864

typedef struct {
    float lines[SN_FRAMES][SN_BINS];
    float near_[SN_NEAR][SN_FEATURES];
    float far_[SN_FAR][SN_FEATURES];
    float steps[SN_STEPS][SN_FEATURES];
    float recent[SN_SMOOTH];
    int   frames;       /* frames seen; stops counting once everything is full */
    int   tick;         /* position in the ring buffers */
    float raw;          /* score of the last 5 s, 0 = undecided */
    float score;        /* average of the recent scores */
} SpectrumNet;

/** Feed one power spectrum (1025 values), or NULL for silence. Returns true once `score` is valid. */
bool spectrum_net_process(SpectrumNet *n, const float *psd);

/** Work buffer of SN_WORK_FLOATS, free for other use between calls. */
float *spectrum_net_work(void);

#ifdef __cplusplus
}
#endif
