/*
 * support_log.c — recent log output, kept across restarts. See support_log.h.
 */
#include "support_log.h"

#include <string.h>

#define RING_MAGIC  0x4c4f4731u     /* change when the layout changes */

/* ---- Portable part, tested on the host ---- */

bool support_ring_init(SupportRing *r)
{
    if (r->magic == RING_MAGIC && r->total_check == ~r->total) {
        return true;
    }
    r->magic       = RING_MAGIC;
    r->total       = 0;
    r->total_check = ~0u;
    return false;
}

void support_ring_write(SupportRing *r, const char *src, size_t n)
{
    for (size_t i = 0; i < n; i++) {
        r->data[(r->total + i) % SUPPORT_LOG_SIZE] = src[i];
    }
    r->total      += (uint32_t)n;
    r->total_check = ~r->total;
}

uint32_t support_ring_start(const SupportRing *r)
{
    return r->total > SUPPORT_LOG_SIZE ? r->total - SUPPORT_LOG_SIZE : 0;
}

size_t support_ring_read(const SupportRing *r, uint32_t *pos, char *dst, size_t n)
{
    if (*pos < support_ring_start(r)) {
        *pos = support_ring_start(r);
    }
    size_t got = 0;
    while (got < n && *pos < r->total) {
        dst[got++] = r->data[(*pos)++ % SUPPORT_LOG_SIZE];
    }
    return got;
}

void support_redact(char *text, const char *const *secrets, size_t n_secrets)
{
    for (size_t i = 0; i < n_secrets; i++) {
        const size_t len = strlen(secrets[i]);
        if (len < 4) continue;
        for (char *p = text; (p = strstr(p, secrets[i])) != NULL; p += len) {
            memset(p, '*', len);
        }
    }
    for (char *p = text; (p = strstr(p, "://")) != NULL; ) {
        p += 3;
        const size_t host = strcspn(p, "/ \"'\r\n");
        char *at = NULL;
        for (size_t i = 0; i < host; i++) {
            if (p[i] == '@') at = &p[i];    /* the last one: passwords may contain '@' */
        }
        char *colon = at ? memchr(p, ':', (size_t)(at - p)) : NULL;
        if (colon) {
            memset(colon + 1, '*', (size_t)(at - colon - 1));
        }
    }
}

/* ---- Device part ---- */

#ifdef ESP_PLATFORM
#include <stdarg.h>
#include <stdio.h>

#include "esp_attr.h"
#include "esp_cache.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

static const char *TAG = "support";

/* ESP-IDF tunes the PSRAM timing at every boot by writing 64 bytes to its very
 * start, which is where this section begins. Leave that part unused. */
static EXT_RAM_NOINIT_ATTR struct {
    // cppcheck-suppress unusedStructMember ; padding, never read
    uint8_t     unused[1024];
    SupportRing ring;
} s_mem;
#define s_ring s_mem.ring

static portMUX_TYPE   s_lock = portMUX_INITIALIZER_UNLOCKED;
static vprintf_like_t s_console;

/* A reset drops whatever is still in the data cache, so write it back. */
static void flush(const void *p, size_t n)
{
    esp_cache_msync((void *)p, n, ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_UNALIGNED);
}

/* Runs in whichever task is logging, some of which have little stack left, so
 * the line is formatted in a shared buffer. */
static SemaphoreHandle_t s_line_mutex;
static char              s_line[256];

static void keep(const char *fmt, va_list args)
{
    char *const line = s_line;
    va_list copy;
    va_copy(copy, args);
    int n = vsnprintf(line, sizeof(s_line), fmt, copy);
    va_end(copy);
    if (n >= (int)sizeof(s_line)) {
        n = sizeof(s_line) - 1;
        line[n - 1] = '\n';
    }
    if (n > 0) {
        portENTER_CRITICAL(&s_lock);
        const uint32_t at = s_ring.total % SUPPORT_LOG_SIZE;
        support_ring_write(&s_ring, line, (size_t)n);
        portEXIT_CRITICAL(&s_lock);

        const size_t first = (size_t)n < SUPPORT_LOG_SIZE - at ? (size_t)n : SUPPORT_LOG_SIZE - at;
        flush(&s_ring.data[at], first);
        if (first < (size_t)n) flush(s_ring.data, (size_t)n - first);
        flush(&s_ring, offsetof(SupportRing, data));
    }
}

static int capture(const char *fmt, va_list args)
{
    if (xSemaphoreTake(s_line_mutex, pdMS_TO_TICKS(20)) == pdTRUE) {
        keep(fmt, args);
        xSemaphoreGive(s_line_mutex);
    }
    return s_console(fmt, args);
}

void support_log_start(void)
{
    static StaticSemaphore_t mutex;
    s_line_mutex = xSemaphoreCreateMutexStatic(&mutex);
    const bool kept = support_ring_init(&s_ring);
    s_console = esp_log_set_vprintf(capture);
    ESP_LOGI(TAG, "======== boot, earlier log %s ========", kept ? "kept" : "not available");
}

uint32_t support_log_begin(void)
{
    portENTER_CRITICAL(&s_lock);
    const uint32_t pos = support_ring_start(&s_ring);
    portEXIT_CRITICAL(&s_lock);
    return pos;
}

size_t support_log_read(uint32_t *pos, char *dst, size_t n)
{
    portENTER_CRITICAL(&s_lock);
    const size_t got = support_ring_read(&s_ring, pos, dst, n);
    portEXIT_CRITICAL(&s_lock);
    return got;
}
#endif /* ESP_PLATFORM */
