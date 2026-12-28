#include "spectrum_net.h"

#include <math.h>
#include <stdint.h>
#include <string.h>

#include "spectrum_model.h"

#define FIRST   8       /* first line used */
#define AROUND  32      /* each line is compared with the average of +-32 lines */
#define SPAN    (FIRST + SN_BINS + 64)
#define PSD_N   1025

/*
 * One work buffer for every layer. A layer reads its input from the end of the
 * buffer and writes from the start; with stride 2 the writes never catch up
 * with the reads as long as MARGIN floats are free (checked for all layers).
 */
#define MARGIN  64
static float s_work[SN_WORK_FLOATS];
_Static_assert(SN_WORK_FLOATS >= 400 * 12 + MARGIN, "largest layer output is 400x12");
_Static_assert(SN_WORK_FLOATS >= SPAN, "also holds the log spectrum");

float *spectrum_net_work(void)
{
    return s_work;
}

static float dot(const int8_t *w, const float *x, int n)
{
    float a = 0.f, b = 0.f;
    int i = 0;
    for (; i + 1 < n; i += 2) {
        a += (float)w[i] * x[i];
        b += (float)w[i + 1] * x[i + 1];
    }
    if (i < n) {
        a += (float)w[i] * x[i];
    }
    return a + b;
}

/* Log power of each line against its surroundings: removes level and microphone colour. */
static void whiten(const float *psd, float *out)
{
    float *y = s_work;
    float mean = 0.f, sum = 0.f;
    for (int i = 0; i < PSD_N; i++) {
        mean += psd[i];
    }
    const float floor_ = 1e-9f * mean / PSD_N + 1e-14f;
    for (int i = 0; i < SPAN; i++) {
        y[i] = logf(psd[i] + floor_);
    }
    int lo = 0, hi = 0;     /* sum covers [lo, hi) */
    for (int i = FIRST; i < FIRST + SN_BINS; i++) {
        const int l = i > AROUND ? i - AROUND : 0;
        const int h = i + AROUND + 1 < SPAN ? i + AROUND + 1 : SPAN;
        while (hi < h) {
            sum += y[hi++];
        }
        while (lo < l) {
            sum -= y[lo++];
        }
        float v = y[i] - sum / (float)(h - l);
        v = v < -4.f ? -4.f : v > 7.f ? 7.f : v;
        out[i - FIRST] = 0.5f * v;
    }
}

/* Convolution with stride 2, then ReLU, from and to the start of s_work ([position][channel]). */
static void conv(const SnLayer *l, int len)
{
    float *in = s_work + SN_WORK_FLOATS - len * l->in;
    memmove(in, s_work, (size_t)(len * l->in) * sizeof(float));
    float *out = s_work;
    float row[SN_FEATURES];     /* inputs may be overwritten only once the whole row is done */
    const int half = l->width / 2;
    for (int p = 0; p < len; p += 2) {
        const int a = p - half < 0 ? half - p : 0;
        const int b = p + half >= len ? len - 1 - p + half : l->width - 1;
        const float *x = in + (p - half + a) * l->in;
        for (int c = 0; c < l->out; c++) {
            const int8_t *w = l->w + (c * l->width + a) * l->in;
            const float v = l->scale[c] * dot(w, x, (b - a + 1) * l->in) + l->bias[c];
            row[c] = v > 0.f ? v : 0.f;
        }
        memcpy(out, row, (size_t)l->out * sizeof(float));
        out += l->out;
    }
}

static void dense(const SnLayer *l, const float *in, float *out)
{
    for (int c = 0; c < l->out; c++) {
        const float v = l->scale[c] * dot(l->w + c * l->in, in, l->in) + l->bias[c];
        out[c] = v > 0.f ? v : 0.f;
    }
}

/* One step of a convolution over time; `ring` holds the frames, `t` is the newest. */
static void over_time(const SnLayer *l, const float (*ring)[SN_FEATURES], int size, int t, int apart, float *out)
{
    for (int c = 0; c < l->out; c++) {
        float v = 0.f;
        for (int k = 0; k < l->width; k++) {
            const int at = (t - (l->width - 1 - k) * apart) % size;
            v += dot(l->w + (c * l->width + k) * l->in, ring[at], l->in);
        }
        v = l->scale[c] * v + l->bias[c];
        out[c] = v > 0.f ? v : 0.f;
    }
}

bool spectrum_net_process(SpectrumNet *n, const float *psd)
{
    enum { NEED_LINES = SN_FRAMES, NEED_NEAR = NEED_LINES + SN_NEAR - 1, NEED_FAR = NEED_NEAR + SN_FAR - 1,
           NEED_STEPS = NEED_FAR + SN_STEPS - 1, FULL = NEED_STEPS + SN_SMOOTH };
    /* Common multiple of the ring sizes (3, 5, 9, 25, 16), so positions stay continuous. */
    enum { CYCLE = 3600 };

    if (n->tick >= 2 * CYCLE) {
        n->tick -= CYCLE;
    }
    const int t = n->tick + CYCLE;      /* never negative after subtracting */
    n->tick++;
    if (n->frames < FULL) {
        n->frames++;
    }

    if (psd != NULL) {
        whiten(psd, n->lines[t % SN_FRAMES]);
    } else {
        memset(n->lines[t % SN_FRAMES], 0, sizeof(n->lines[0]));
    }
    if (n->frames < NEED_LINES) {
        return false;
    }

    /* First layer: input channels are this frame, the one before, the one before that. */
    const SnLayer *l = &SN_CONV[0];
    const float *in[SN_FRAMES];
    for (int k = 0; k < SN_FRAMES; k++) {
        in[k] = n->lines[(t - k) % SN_FRAMES];
    }
    float *o = s_work;
    const int half = l->width / 2;
    for (int p = 0; p < SN_BINS; p += 2) {
        const int a = p - half < 0 ? half - p : 0;
        const int b = p + half >= SN_BINS ? SN_BINS - 1 - p + half : l->width - 1;
        for (int c = 0; c < l->out; c++) {
            float v = 0.f;
            for (int k = 0; k < SN_FRAMES; k++) {   /* stored [out][frame][width] */
                v += dot(l->w + (c * SN_FRAMES + k) * l->width + a, in[k] + p - half + a, b - a + 1);
            }
            v = l->scale[c] * v + l->bias[c];
            *o++ = v > 0.f ? v : 0.f;
        }
    }
    conv(&SN_CONV[1], 400);
    conv(&SN_CONV[2], 200);
    conv(&SN_CONV[3], 100);
    conv(&SN_CONV[4], 50);                  /* 25 positions x 48 */
    for (int p = 0; p < 13; p++) {          /* average pairs; the last one stands alone */
        for (int c = 0; c < SN_FEATURES; c++) {
            const float x = s_work[2 * p * SN_FEATURES + c];
            s_work[p * SN_FEATURES + c] = p < 12 ? 0.5f * (x + s_work[(2 * p + 1) * SN_FEATURES + c]) : x;
        }
    }
    dense(&SN_DENSE, s_work, n->near_[t % SN_NEAR]);
    if (n->frames < NEED_NEAR) {
        return false;
    }
    over_time(&SN_NEAR_LAYER, (const float (*)[SN_FEATURES])n->near_, SN_NEAR, t, 1, n->far_[t % SN_FAR]);
    if (n->frames < NEED_FAR) {
        return false;
    }
    over_time(&SN_FAR_LAYER, (const float (*)[SN_FEATURES])n->far_, SN_FAR, t, 2, n->steps[t % SN_STEPS]);
    if (n->frames < NEED_STEPS) {
        return false;
    }

    float v = SN_HEAD_BIAS;
    for (int c = 0; c < SN_FEATURES; c++) {
        float sum = 0.f, top = 0.f;         /* values are never negative */
        for (int i = 0; i < SN_STEPS; i++) {
            const float x = n->steps[i][c];
            sum += x;
            top = x > top ? x : top;
        }
        v += SN_HEAD[c] * sum / SN_STEPS + SN_HEAD[SN_FEATURES + c] * top;
    }
    n->raw = v;
    n->recent[t % SN_SMOOTH] = v;
    const int have = n->frames - NEED_STEPS + 1 < SN_SMOOTH ? n->frames - NEED_STEPS + 1 : SN_SMOOTH;
    float sum = 0.f;
    for (int i = 0; i < have; i++) {
        sum += n->recent[(t - i) % SN_SMOOTH];
    }
    n->score = sum / (float)have;
    return true;
}
