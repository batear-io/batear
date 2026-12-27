/*
 * support_log.h — keeps recent log output in PSRAM for GET /api/support
 *
 * The buffer is not cleared at boot, so after a crash or restart it still
 * holds what was logged before. Only a power loss empties it.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define SUPPORT_LOG_SIZE    (256u * 1024u)  /* power of two */

/* Byte ring. `total` counts every byte written; positions are in that count. */
typedef struct {
    uint32_t magic;
    uint32_t total;
    uint32_t total_check;   /* ~total */
    char     data[SUPPORT_LOG_SIZE];
} SupportRing;

/* Keep the contents if they are intact, else start empty. Returns true if kept. */
bool support_ring_init(SupportRing *r);
void support_ring_write(SupportRing *r, const char *src, size_t n);
/* Oldest position still held. */
uint32_t support_ring_start(const SupportRing *r);
/* Copy up to n bytes from *pos and advance it. If the writer overtook *pos,
 * continue at the oldest byte. Returns 0 at the end. */
size_t support_ring_read(const SupportRing *r, uint32_t *pos, char *dst, size_t n);

/* Overwrite with '*', in place, every occurrence of the secrets and any
 * password in a URL (scheme://user:password@host). Secrets shorter than 4
 * characters are skipped: they would match ordinary text. */
void support_redact(char *text, const char *const *secrets, size_t n_secrets);

/* Start capturing ESP_LOGx output. Call first in app_main. */
void support_log_start(void);
uint32_t support_log_begin(void);
size_t support_log_read(uint32_t *pos, char *dst, size_t n);

#ifdef __cplusplus
}
#endif
