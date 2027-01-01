#pragma once
#include "recomp_platform.h"
void rp_touch(bool enabled);
void rp_prepare(void);
RpDisplay rp_mode(void);
void rp_update(RpHost *host);
void rp_suspend(RpHost *host, bool suspended);
void rp_stop(RpHost *host);
