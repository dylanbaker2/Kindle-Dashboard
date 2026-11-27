#!/bin/sh
# Kindle dashboard loop: fetch the image, show it, wait, repeat.
# Any tap on the screen (or button press) exits and brings the normal Kindle back.

DIR="/mnt/us/dashboard"
. "$DIR/config.sh"
IMG="$DIR/dash.png"
TMP="$DIR/dash.tmp"
EXIT_FLAG="/tmp/dashboard_exit"
LOG="$DIR/dash.log"

log() { echo "$(date '+%F %T') $*" >> "$LOG"; }

show() {
    if [ -x /usr/sbin/eips ]; then
        /usr/sbin/eips -f -g "$1" >/dev/null 2>&1 && return
    fi
    /mnt/us/libkh/bin/fbink -q -f -g file="$1" >/dev/null 2>&1
}

message() {
    /usr/sbin/eips 2 2 "$1" >/dev/null 2>&1 || /mnt/us/libkh/bin/fbink -q -y 2 "$1"
}

wait_for_wifi() {
    lipc-set-prop com.lab126.cmd wirelessEnable 1 >/dev/null 2>&1
    i=0
    while [ $i -lt 60 ]; do
        [ "$(lipc-get-prop com.lab126.wifid cmState 2>/dev/null)" = "CONNECTED" ] && return 0
        sleep 1
        i=$((i + 1))
    done
    return 1
}

fetch() {
    rm -f "$TMP"
    curl -fsS --max-time 60 -o "$TMP" "$DASH_URL" 2>>"$LOG" ||
        curl -fsS -k --max-time 60 -o "$TMP" "$DASH_URL" 2>>"$LOG"
    # only accept it if it really is a PNG
    [ -s "$TMP" ] && [ "$(head -c 4 "$TMP" | tail -c 3)" = "PNG" ] && mv "$TMP" "$IMG"
}

cleanup() {
    log "stopping"
    for p in $WATCHERS; do kill "$p" 2>/dev/null; done
    rm -f "$EXIT_FLAG" "$DIR/running.pid"
    lipc-set-prop com.lab126.powerd preventScreenSaver 0 >/dev/null 2>&1
    start lab126_gui >/dev/null 2>&1 || /etc/init.d/framework start >/dev/null 2>&1
    exit 0
}

watch_input() {
    # one background reader per input device; the first event sets the exit flag
    WATCHERS=""
    for dev in /dev/input/event*; do
        ( dd if="$dev" bs=16 count=1 >/dev/null 2>&1 && touch "$EXIT_FLAG" ) &
        WATCHERS="$WATCHERS $!"
    done
}

# ---- start
echo $$ > "$DIR/running.pid"
rm -f "$EXIT_FLAG"
log "starting, refresh every ${REFRESH_MINUTES} min"
trap cleanup TERM INT

lipc-set-prop com.lab126.powerd preventScreenSaver 1 >/dev/null 2>&1
sleep 3   # let the tap that launched us finish before the Kindle UI goes away
stop lab126_gui >/dev/null 2>&1 || /etc/init.d/framework stop >/dev/null 2>&1
sleep 2

[ -s "$IMG" ] && show "$IMG" || message "Loading dashboard..."
first=1

while true; do
    if wait_for_wifi && fetch; then
        show "$IMG"
        log "updated"
    else
        log "update failed (wifi: $(lipc-get-prop com.lab126.wifid cmState 2>/dev/null))"
    fi

    if [ $first -eq 1 ]; then
        sleep 2
        watch_input
        first=0
    fi

    # wait for the next refresh, checking for a tap every few seconds
    waited=0
    while [ $waited -lt $((REFRESH_MINUTES * 60)) ]; do
        [ -f "$EXIT_FLAG" ] && cleanup
        sleep 3
        waited=$((waited + 3))
    done
done
