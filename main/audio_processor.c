/*
 * audio_processor.c — FFT + Hanning + PSD (ESP-DSP)
 */

#include "audio_processor.h"

#include <math.h>

#include "sdkconfig.h"
#include "dsps_fft2r.h"
#include "esp_log.h"

static const char *TAG = "audio_proc";

static float __attribute__((aligned(16))) s_window[AUDIO_PROC_FFT_SIZE];
static float __attribute__((aligned(16))) s_psd[AUDIO_PROC_PSD_BINS];
static float s_last_rms;

static void build_hanning(void)
{
    const int n = AUDIO_PROC_FFT_SIZE;
    if (n == 1) {
        s_window[0] = 1.f;
        return;
    }
    const float scale = 2.f * (float)M_PI / (float)(n - 1);
    for (int i = 0; i < n; i++) {
        s_window[i] = 0.5f * (1.f - cosf(scale * (float)i));
    }
}

esp_err_t audio_processor_init(void)
{
    build_hanning();
    esp_err_t err = dsps_fft2r_init_fc32(NULL, CONFIG_DSP_MAX_FFT_SIZE);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "dsps_fft2r_init_fc32 failed: %s", esp_err_to_name(err));
        return err;
    }
    ESP_LOGI(TAG, "FFT init OK (max=%d, N=%d)", CONFIG_DSP_MAX_FFT_SIZE, AUDIO_PROC_FFT_SIZE);
    return ESP_OK;
}

void audio_processor_deinit(void)
{
    dsps_fft2r_deinit_fc32();
}

// cppcheck-suppress unusedFunction
const float *audio_processor_window(void)
{
    return s_window;
}

float audio_processor_prepare_fft_input(float *fft_io, const int32_t *pcm, int n_samples)
{
    if (fft_io == NULL || pcm == NULL || n_samples != AUDIO_PROC_FFT_SIZE) {
        return 0.f;
    }

    const float inv_full_scale = 1.f / 2147483648.f;
    double sum_sq = 0.0;

    for (int i = 0; i < AUDIO_PROC_FFT_SIZE; i++) {
        const float x  = (float)pcm[i] * inv_full_scale;
        const float wx = x * s_window[i];
        fft_io[2 * i]     = wx;
        fft_io[2 * i + 1] = 0.f;
        sum_sq += (double)wx * (double)wx;
    }

    s_last_rms = (float)sqrt(sum_sq / (double)AUDIO_PROC_FFT_SIZE);
    return s_last_rms;
}

esp_err_t audio_processor_fft_forward(float *fft_io)
{
    if (fft_io == NULL) {
        return ESP_ERR_INVALID_ARG;
    }
    esp_err_t err = dsps_fft2r_fc32(fft_io, AUDIO_PROC_FFT_SIZE);
    if (err != ESP_OK) {
        return err;
    }
    return dsps_bit_rev_fc32(fft_io, AUDIO_PROC_FFT_SIZE);
}

void audio_processor_psd_from_fft(const float *fft_complex, float *psd_out)
{
    if (fft_complex == NULL || psd_out == NULL) {
        return;
    }
    for (int k = 0; k < AUDIO_PROC_PSD_BINS; k++) {
        const float re = fft_complex[2 * k];
        const float im = fft_complex[2 * k + 1];
        psd_out[k]     = re * re + im * im;
    }
}

esp_err_t audio_processor_compute_psd(float *fft_work, const int32_t *pcm, int n_samples)
{
    if (fft_work == NULL) {
        return ESP_ERR_INVALID_ARG;
    }
    if (pcm != NULL) {
        audio_processor_prepare_fft_input(fft_work, pcm, n_samples);
    }
    esp_err_t err = audio_processor_fft_forward(fft_work);
    if (err != ESP_OK) {
        return err;
    }
    audio_processor_psd_from_fft(fft_work, s_psd);
    return ESP_OK;
}

const float *audio_processor_last_psd(void)
{
    return s_psd;
}

float audio_processor_last_rms(void)
{
    return s_last_rms;
}
