#!/bin/sh
# Name: Dashboard
# Author: Dylan
# DontUseFBInk
# Starts the home dashboard. Tap "Today's checklist" to tick off tasks;
# tap anywhere else on the dashboard to get back to the normal Kindle.
if [ -f /mnt/us/dashboard/running.pid ] && kill -0 "$(cat /mnt/us/dashboard/running.pid)" 2>/dev/null; then
    exit 0
fi
chmod +x /mnt/us/dashboard/dash.sh 2>/dev/null
nohup setsid /bin/sh /mnt/us/dashboard/dash.sh >/dev/null 2>&1 &
exit 0
