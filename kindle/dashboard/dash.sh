#!/bin/sh
# Kindle dashboard loop: fetch the image, show it, wait, repeat.
#
# Taps:
#   dashboard:      "Today's checklist" button opens the checklist; anywhere else exits to the normal Kindle
#   checklist page: tap a task to tick or untick it; "Dashboard" button or empty space goes back
#   any button press (e.g. power) exits.
# The checklist page goes back to the dashboard on its own after a few idle minutes.
# Ticks are kept on the Kindle (dashboard/ticks/<date>), so they start fresh each day.

DIR="/mnt/us/dashboard"
. "$DIR/config.sh"
: "${REFRESH_MINUTES:=15}"
: "${CHECKLIST_IDLE_MINUTES:=5}"
# touchscreen calibration, only needed if taps land in the wrong place (see dash.log)
: "${TOUCH_SWAP:=0}"
: "${TOUCH_FLIP_X:=0}"
: "${TOUCH_FLIP_Y:=0}"
: "${TOUCH_MAX_X:=0}"   # 0 = same as the screen width
: "${TOUCH_MAX_Y:=0}"
: "${TOUCH_DEVICE:=}"   # e.g. /dev/input/event1 to pick the touchscreen by hand

BASE="${DASH_URL%.png}"
IMG="$DIR/dash.png"
TMP="$DIR/dash.tmp"
CL="$DIR/checklist"       # checklist page, task pictures and tap map (map.txt)
TICKS="$DIR/ticks"
EXIT_FLAG="/tmp/dashboard_exit"
MODE_FILE="/tmp/dashboard_mode"     # dash or list
LAST_TAP="/tmp/dashboard_last_tap"
LOCK="/tmp/dashboard_draw.lock"
EV="/tmp/dashboard_events"
LOG="$DIR/dash.log"
FBINK=/mnt/us/libkh/bin/fbink

log() { echo "$(date '+%F %T') $*" >> "$LOG"; }

# keep the log from growing forever
[ -f "$LOG" ] && [ "$(wc -c < "$LOG")" -gt 200000 ] && tail -n 500 "$LOG" > "$LOG.old" && mv "$LOG.old" "$LOG"

lock() {
    i=0
    while ! mkdir "$LOCK" 2>/dev/null; do
        sleep 1
        i=$((i + 1))
        [ $i -ge 10 ] && break   # never wait forever on a stale lock
    done
}
unlock() { rmdir "$LOCK" 2>/dev/null; }

show() {
    if [ -x "$FBINK" ]; then
        "$FBINK" -q -f -c -g file="$1" >>"$LOG" 2>&1 && return
        log "fbink failed ($?), trying eips"
    fi
    /usr/sbin/eips -f -g "$1" >>"$LOG" 2>&1 || log "eips failed ($?)"
}

# draw a small picture at x,y (pixels) without redrawing the whole screen
draw_at() {
    if [ -x "$FBINK" ]; then
        "$FBINK" -q -g file="$1",x="$2",y="$3" >>"$LOG" 2>&1 && return
        log "fbink failed drawing $1 ($?), trying eips"
    fi
    /usr/sbin/eips -g "$1" -x "$2" -y "$3" >>"$LOG" 2>&1 || log "eips failed drawing $1 ($?)"
}

message() {
    /usr/sbin/eips 2 2 "$1" >/dev/null 2>&1 || "$FBINK" -q -y 2 "$1"
}

wait_for_wifi() {
    lipc-set-prop com.lab126.cmd wirelessEnable 1 >/dev/null 2>&1
    i=0
    while [ $i -lt 60 ]; do
        [ "$(lipc-get-prop com.lab126.wifid cmState 2>/dev/null)" = "CONNECTED" ] && return 0
        sleep 1
        i=$((i + 1))
    done
    log "wifi not reported CONNECTED (state: $(lipc-get-prop com.lab126.wifid cmState 2>&1)), trying anyway"
    return 0
}

# download URL to OUT; returns 0 on success
download() {
    rm -f "$2"
    curl -fsS -L --max-time 60 -o "$2" "$1" 2>>"$LOG" && return 0
    log "curl failed for ${1##*/}, retrying without certificate check"
    curl -fsS -L -k --max-time 60 -o "$2" "$1" 2>>"$LOG" && return 0
    if command -v wget >/dev/null 2>&1; then
        wget -q -O "$2" "$1" 2>>"$LOG" && return 0
    fi
    rm -f "$2"
    return 1
}

is_png() {
    size=$(wc -c < "$1" 2>/dev/null || echo 0)
    [ "$size" -gt 100 ] && [ "$(dd if="$1" bs=1 skip=1 count=3 2>/dev/null)" = "PNG" ]
}

fetch() {
    download "$DASH_URL" "$TMP"
    rc=$?
    log "download rc=$rc size=$(wc -c < "$TMP" 2>/dev/null || echo 0)"
    is_png "$TMP" && mv "$TMP" "$IMG"
}

# ---- checklist files

map_value() { awk -v k="$1" '$1 == k { print $2; exit }' "$CL/map.txt" 2>/dev/null; }
mode() { cat "$MODE_FILE" 2>/dev/null || echo dash; }
has_checklist() { grep -q '^list task ' "$CL/map.txt" 2>/dev/null && [ -s "$CL/page.png" ]; }

# fetch the tap map; when it has changed (new day or new tasks), fetch the checklist pictures too
update_checklist() {
    mkdir -p "$CL" "$TICKS"
    download "$BASE.txt" "$CL/new.txt" || { log "no checklist map"; return 1; }
    grep -q '^date ' "$CL/new.txt" || { log "checklist map looks wrong"; rm -f "$CL/new.txt"; return 1; }
    new=$(awk '$1 == "version" { print $2 }' "$CL/new.txt")
    if [ -n "$new" ] && [ "$new" = "$(map_value version)" ]; then
        rm -f "$CL/new.txt"
        return 0
    fi
    log "checklist changed ($new), fetching pictures"
    rm -rf "$CL/next"
    mkdir -p "$CL/next"
    ok=1
    if grep -q '^list task ' "$CL/new.txt"; then
        download "$BASE-checklist.png" "$CL/next/page.png" && is_png "$CL/next/page.png" || ok=0
        for id in $(awk '$1 == "list" && $2 == "task" { print $3 }' "$CL/new.txt"); do
            for s in todo done; do
                download "$BASE-$id-$s.png" "$CL/next/$id-$s.png" && is_png "$CL/next/$id-$s.png" || ok=0
            done
        done
    fi
    if [ $ok = 0 ]; then
        log "checklist pictures failed, keeping the old ones"
        rm -rf "$CL/next" "$CL/new.txt"
        return 1
    fi
    mv "$CL/new.txt" "$CL/next/map.txt"
    lock
    rm -rf "$CL/old"
    mkdir -p "$CL/old"
    mv "$CL"/*.png "$CL/map.txt" "$CL/old/" 2>/dev/null
    mv "$CL/next"/* "$CL/"
    rmdir "$CL/next"
    rm -rf "$CL/old"
    unlock
    # keep only today's ticks
    today=$(map_value date)
    for f in "$TICKS"/*; do
        [ -f "$f" ] && [ "${f##*/}" != "$today" ] && rm -f "$f"
    done
    return 0
}

tick_file() { echo "$TICKS/$(map_value date)"; }

task_xy() { awk -v id="$1" '$1 == "list" && $2 == "task" && $3 == id { print $4, $5; exit }' "$CL/map.txt"; }

draw_ticks() {
    f=$(tick_file)
    [ -f "$f" ] || return
    for id in $(cat "$f"); do
        xy=$(task_xy "$id")
        [ -n "$xy" ] && [ -f "$CL/$id-done.png" ] && draw_at "$CL/$id-done.png" $xy
    done
}

# show whichever page we're on (call with the lock held)
redraw() {
    if [ "$(mode)" = list ] && has_checklist; then
        show "$CL/page.png"
        draw_ticks
    else
        echo dash > "$MODE_FILE"
        [ -s "$IMG" ] && show "$IMG"
    fi
}

open_checklist() {
    if ! has_checklist; then
        log "checklist not downloaded yet"
        return 1
    fi
    echo list > "$MODE_FILE"
    lock; redraw; unlock
}

back_to_dashboard() {
    echo dash > "$MODE_FILE"
    lock; redraw; unlock
}

toggle() {
    id="$1"
    f=$(tick_file)
    xy=$(task_xy "$id")
    [ -n "$xy" ] || return
    if grep -qx "$id" "$f" 2>/dev/null; then
        grep -vx "$id" "$f" > "$f.tmp"
        mv "$f.tmp" "$f"
        state=todo
    else
        echo "$id" >> "$f"
        state=done
    fi
    lock; draw_at "$CL/$id-$state.png" $xy; unlock
    log "task $id: $state"
}

# ---- touch input

# the input device that reports positions (the touchscreen): one named like a touchscreen
# if there is one, otherwise the first that reports absolute positions
touch_device() {
    [ -n "$TOUCH_DEVICE" ] && { echo "$TOUCH_DEVICE"; return; }
    awk 'function flush() {
             if (ev != "" && abs) {
                 if (first == "") first = ev
                 if (named == "" && tolower(name) ~ /touch|cyttsp|zforce|pt_mt|elan|synaptics|goodix|icn/) named = ev
             }
             name = ""; ev = ""; abs = 0
         }
         /^I:/ { flush() }
         /^N: Name=/ { name = $0 }
         /^H: Handlers=/ { if (match($0, /event[0-9]+/)) ev = "/dev/input/" substr($0, RSTART, RLENGTH) }
         /^B: ABS=/ { if ($2 != "ABS=0") abs = 1 }
         END { flush(); print (named != "" ? named : first) }' /proc/bus/input/devices 2>/dev/null
}

# one line per input device in the log: event node, name, whether it reports positions
log_devices() {
    awk '/^I:/ { if (ev != "") print ev, name, abs; name = ""; ev = ""; abs = "" }
         /^N: Name=/ { name = substr($0, 9) }
         /^H: Handlers=/ { if (match($0, /event[0-9]+/)) ev = substr($0, RSTART, RLENGTH) }
         /^B: ABS=/ { abs = "(" $2 ")" }
         END { if (ev != "") print ev, name, abs }' /proc/bus/input/devices 2>/dev/null |
    while read line; do log "input device: $line"; done
}

# what's under screen point x,y on page p: prints "kind id"
hit() {
    awk -v x="$1" -v y="$2" -v p="$3" '$1 == p && NF >= 7 && x >= $4 && x < $4 + $6 && y >= $5 && y < $5 + $7 { print $2, $3; exit }' \
        "$CL/map.txt" 2>/dev/null
}

on_tap() {
    rx=$1; ry=$2
    sw=$(awk '$1 == "screen" { print $2; exit }' "$CL/map.txt" 2>/dev/null); sw=${sw:-1072}
    sh=$(awk '$1 == "screen" { print $3; exit }' "$CL/map.txt" 2>/dev/null); sh=${sh:-1448}
    tx=$rx; ty=$ry
    if [ "$TOUCH_SWAP" = 1 ]; then t=$tx; tx=$ty; ty=$t; fi
    [ "$TOUCH_MAX_X" -gt 0 ] && tx=$((tx * sw / TOUCH_MAX_X))
    [ "$TOUCH_MAX_Y" -gt 0 ] && ty=$((ty * sh / TOUCH_MAX_Y))
    [ "$TOUCH_FLIP_X" = 1 ] && tx=$((sw - 1 - tx))
    [ "$TOUCH_FLIP_Y" = 1 ] && ty=$((sh - 1 - ty))

    page=$(mode)
    set -- $(hit "$tx" "$ty" "$page")
    log "tap raw=$rx,$ry screen=$tx,$ty page=$page -> ${1:-nothing} $2"
    date +%s > "$LAST_TAP"
    case "$page:$1" in
        dash:button) open_checklist || touch "$EXIT_FLAG" ;;
        dash:*)      [ -s "$CL/map.txt" ] || log "no checklist map yet"; touch "$EXIT_FLAG" ;;
        list:task)   toggle "$2" ;;
        list:*)      back_to_dashboard ;;   # "Dashboard" button or empty space
    esac
}

# od prints each 16-byte input event on one line as 8 numbers:
# sec sec usec usec type code value value  (32-bit Kindle)
od_events() {
    if [ "$OD_NEW" = 1 ]; then od -An -v -tu2; else od -v -d | sed 's/^[0-7]* *//'; fi
}

read_taps() {
    dev="$1"
    if echo ab | od -An -v -tu2 >/dev/null 2>&1; then OD_NEW=1; else OD_NEW=0; fi
    exec 3< "$dev"
    x=-1; y=-1
    while :; do
        # one read returns whatever events are waiting (up to 64)
        dd bs=1024 count=1 <&3 2>/dev/null | od_events > "$EV" || break
        lift=0
        if [ "${dumped:-0}" -lt 4 ]; then
            dumped=$(( ${dumped:-0} + 1 ))
            log "touch events (type:code=value): $(awk 'NF >= 8 && $5 != 0 { printf "%s:%s=%s ", $5, $6, $7 + 65536 * $8 }' "$EV")"
        fi
        while read s1 s2 u1 u2 t c v1 v2; do
            case "$t:$c" in
                3:53|3:0) x=$v1 ;;                             # ABS_MT_POSITION_X / ABS_X
                3:54|3:1) y=$v1 ;;                             # ABS_MT_POSITION_Y / ABS_Y
                3:57) [ "$v2" = 65535 ] && lift=1 ;;           # tracking id -1: finger lifted
                1:330) [ "$v1" = 0 ] && lift=1 ;;              # BTN_TOUCH released
            esac
        done < "$EV"
        if [ $lift = 1 ] && [ "$x" -ge 0 ] && [ "$y" -ge 0 ]; then
            on_tap "$x" "$y"
            x=-1; y=-1
        fi
        [ -f "$EXIT_FLAG" ] && return
    done
    # couldn't decode touches: fall back to "any tap exits"
    log "can't read touch positions, any tap will exit"
    dd bs=16 count=1 <&3 >/dev/null 2>&1 && touch "$EXIT_FLAG"
}

cleanup() {
    log "stopping"
    for p in $WATCHERS; do kill "$p" 2>/dev/null; done
    rm -f "$EXIT_FLAG" "$DIR/running.pid" "$MODE_FILE" "$LAST_TAP" "$EV"
    rmdir "$LOCK" 2>/dev/null
    lipc-set-prop com.lab126.powerd preventScreenSaver 0 >/dev/null 2>&1
    start lab126_gui >/dev/null 2>&1 || /etc/init.d/framework start >/dev/null 2>&1
    exit 0
}

# other input devices (buttons): a key press exits. Touch-related key events
# (BTN_TOUCH, BTN_TOOL_*, codes 320-335) and positions are ignored, because some
# touchscreens report those on a second device.
watch_keys() {
    dev="$1"
    if echo ab | od -An -v -tu2 >/dev/null 2>&1; then OD_NEW=1; else OD_NEW=0; fi
    exec 4< "$dev"
    while :; do
        keys=$(dd bs=1024 count=1 <&4 2>/dev/null | od_events |
               awk 'NF >= 8 && $5 == 1 && $7 == 1 && ($6 < 320 || $6 > 335) { printf "%s ", $6 }') || break
        if [ -n "$keys" ]; then
            log "button press (key $keys) on ${dev##*/}, exiting"
            touch "$EXIT_FLAG"
            return
        fi
        [ -f "$EXIT_FLAG" ] && return
    done
}

watch_input() {
    WATCHERS=""
    log_devices
    tdev=$(touch_device)
    log "touchscreen: ${tdev:-not found}"
    for dev in /dev/input/event*; do
        if ! command -v od >/dev/null 2>&1; then
            log "od missing: any tap or button exits"
            ( dd if="$dev" bs=16 count=1 >/dev/null 2>&1 && touch "$EXIT_FLAG" ) &
        elif [ "$dev" = "$tdev" ]; then
            read_taps "$dev" &
        else
            watch_keys "$dev" &
        fi
        WATCHERS="$WATCHERS $!"
    done
}

# ---- start
echo $$ > "$DIR/running.pid"
rm -f "$EXIT_FLAG" "$LAST_TAP"
rmdir "$LOCK" 2>/dev/null
echo dash > "$MODE_FILE"
log "starting, refresh every ${REFRESH_MINUTES} min"
trap cleanup TERM INT

lipc-set-prop com.lab126.powerd preventScreenSaver 1 >/dev/null 2>&1
sleep 3   # let the tap that launched us finish before the Kindle UI goes away
stop lab126_gui >/dev/null 2>&1 || /etc/init.d/framework stop >/dev/null 2>&1
sleep 2

[ -s "$IMG" ] && show "$IMG" || message "Loading dashboard..."
log "wifi state at start: $(lipc-get-prop com.lab126.wifid cmState 2>&1)"
sleep 2
watch_input   # taps work straight away, even while loading

while true; do
    if wait_for_wifi && fetch; then
        update_checklist
        has_checklist || echo dash > "$MODE_FILE"   # e.g. the night screen has no checklist
        lock; redraw; unlock
        log "updated"
    else
        log "update failed (wifi: $(lipc-get-prop com.lab126.wifid cmState 2>/dev/null))"
    fi

    # wait for the next refresh, checking for an exit every second
    waited=0
    while [ $waited -lt $((REFRESH_MINUTES * 60)) ]; do
        [ -f "$EXIT_FLAG" ] && cleanup
        if [ "$(mode)" = list ]; then
            last=$(cat "$LAST_TAP" 2>/dev/null || echo 0)
            if [ $(( $(date +%s) - last )) -gt $((CHECKLIST_IDLE_MINUTES * 60)) ]; then
                log "checklist idle, back to the dashboard"
                back_to_dashboard
            fi
        fi
        sleep 1
        waited=$((waited + 1))
    done
done
