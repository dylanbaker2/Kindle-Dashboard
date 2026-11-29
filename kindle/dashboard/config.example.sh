# Dashboard settings: copy to config.sh on the Kindle and fill in your image address.
# (config.sh is not stored in the repository, so the image address stays private.)
DASH_URL="https://YOUR-USERNAME.github.io/kindle-dashboard/YOUR-IMAGE-NAME.png"
REFRESH_MINUTES=15

# Checklist page: goes back to the dashboard after this many idle minutes
CHECKLIST_IDLE_MINUTES=5

# Touchscreen calibration. Leave these alone unless taps land in the wrong place:
# dash.log records every tap as "raw=x,y screen=x,y", which shows what to change.
TOUCH_SWAP=0      # 1 = touch x/y are swapped
TOUCH_FLIP_X=0    # 1 = touch x runs the other way
TOUCH_FLIP_Y=0    # 1 = touch y runs the other way
TOUCH_MAX_X=0     # touch range if it isn't the screen size (0 = screen size)
TOUCH_MAX_Y=0
