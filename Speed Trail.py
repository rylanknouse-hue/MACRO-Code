# MACRO speed trial - 300 cm x 30 cm subtrack
# Profile: rest -> ramp to target by 45 cm -> hold through the timed middle (50-250 cm)
#          -> ramp down -> full stop by 285 cm.
# Per-wheel PI speed control (encoder speed) on top of a feed-forward PWM.
# Encoders also keep the robot straight (optional line steering if the subtrack has a line).
from basehat import Button, LineFinder
from buildhat import Motor
import math
import time

# ---------------- Hardware ----------------
motorLeft = Motor('A')
motorRight = Motor('B')
sensorLeft = LineFinder(18)
sensorRight = LineFinder(24)
button = Button(5)
motorLeft.plimit(1.0)        # Motor.__init__ caps power at 0.7, which limits top speed
motorRight.plimit(1.0)

# ---------------- Mode ----------------
MODE = 'run'                  # 'ff' = measure feed-forward (do this first), 'run' = the speed trial
TARGET_CMPS = None           # None = ask at start. Announced value, 15-30 cm/s

# ---------------- Geometry (use the SAME wheel value as the mission file) ----------------
WHEEL_DIAM_CM = 3.72
CM_PER_DEG = math.pi * WHEEL_DIAM_CM / 360.0

# ---------------- Track profile (cm along the track) ----------------
S_MID_START = 50.0           # timed segment starts here
S_MID_END = 250.0            # timed segment ends here
S_ACC_END = 45.0             # be at target speed BEFORE the timed segment starts
S_DEC_START = 250.0          # begin slowing when the timed segment ends
S_STOP = 285.0               # cut power here (track ends at 300)
V_START = 6.0                # cm/s command at the moment of leaving rest (overcomes static friction)
V_CREEP = 5.0                # cm/s floor while slowing, so it does not stall early

# ---------------- Control (TUNE) ----------------
DT = 0.05                    # s, control period
FF_OFFSET = 0.114            # from MODE='ff'
FF_PER = 0.0276              # from MODE='ff'  (pwm per cm/s)
KP = 0.010                   # pwm per cm/s of error
KI = 0.030                   # pwm per (cm/s * s)
I_MAX = 5.0                  # integral clamp (KI * I_MAX = 0.15 pwm)
KH = 0.15                    # cm/s of steering per cm of left-right distance difference
PWM_MIN = -0.4               # allow a little reverse torque for braking
PWM_MAX = 1.0                # max pwm; the speed profile, not a cap, prevents overshoot

# ---------------- Optional line steering ----------------
USE_LINE = False             # set True only if the subtrack has a line to follow
LINE = 1                     # same meaning as in the mission file
LINE_STEER = 2.0             # cm/s of steering when one sensor sees the line


# ---------------- Helpers ----------------
def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def set_wheels(left, right):
    """Forward-positive pwm for each wheel (left motor is mounted inverted)."""
    motorLeft.pwm(-clamp(left, -1.0, 1.0))
    motorRight.pwm(clamp(right, -1.0, 1.0))


def ff(v):
    return FF_OFFSET + FF_PER * v if v > 0.5 else 0.0


def wheel_cm():
    """Forward distance of each wheel in cm since power-up. VERIFY signs with the mission bench test."""
    return (-motorLeft.get_position() * CM_PER_DEG,
            motorRight.get_position() * CM_PER_DEG)


def wait_button():
    while button.value != 1:
        time.sleep(0.01)
    while button.value == 1:
        time.sleep(0.01)


def v_ref(s, v_t):
    """Speed command (cm/s) as a function of distance travelled."""
    s = max(s, 0.0)
    if s < S_ACC_END:
        return V_START + (v_t - V_START) * s / S_ACC_END
    if s < S_DEC_START:
        return v_t
    return max(V_CREEP, v_t * (S_STOP - s) / (S_STOP - S_DEC_START))


# ---------------- Feed-forward measurement ----------------
def measure_ff():
    """Drives at two pwm levels and prints FF_PER / FF_OFFSET.
    Needs ~1.5 m of clear floor, or put the robot on a stand."""
    pts = []
    try:
        for p in (0.4, 0.8):
            set_wheels(p, p)
            time.sleep(0.8)                      # let it settle
            a0, b0 = wheel_cm()
            t0 = time.monotonic()
            time.sleep(0.7)
            a1, b1 = wheel_cm()
            t1 = time.monotonic()
            v = ((a1 - a0) + (b1 - b0)) / 2.0 / (t1 - t0)
            pts.append((p, v))
            print("pwm %.1f -> %.1f cm/s" % (p, v))
    finally:
        set_wheels(0, 0)
    (p1, v1), (p2, v2) = pts
    per = (p2 - p1) / (v2 - v1)
    off = p1 - per * v1
    print("Set FF_PER = %.4f and FF_OFFSET = %.3f" % (per, off))
    print("Check: 30 cm/s needs pwm %.2f (must be well under 1.0)" % (off + per * 30))


# ---------------- Speed trial ----------------
def run_speed_trial(v_t):
    assert 15.0 <= v_t <= 30.0, "target must be 15-30 cm/s"
    l0, r0 = wheel_cm()
    pwm_cap = PWM_MAX

    il = ir = 0.0
    pdl = pdr = 0.0
    vl = vr = 0.0
    vslow = 0.0
    t_start = time.monotonic()
    t_prev = t_start
    t_in = t_out = None
    peak = 0.0
    s = 0.0
    next_t = t_start + DT

    try:
        while True:
            time.sleep(max(0.0, next_t - time.monotonic()))
            next_t += DT
            now = time.monotonic()
            a, b = wheel_cm()
            dl, dr = a - l0, b - r0
            s = (dl + dr) / 2.0

            dt = now - t_prev
            t_prev = now
            vl = 0.5 * vl + 0.5 * (dl - pdl) / dt          # light smoothing of encoder speed
            vr = 0.5 * vr + 0.5 * (dr - pdr) / dt
            pdl, pdr = dl, dr

            if t_in is None and s >= S_MID_START:
                t_in = now
            if t_out is None and s >= S_MID_END:
                t_out = now
            if S_MID_START <= s <= S_MID_END:
                vslow = 0.9 * vslow + 0.1 * (vl + vr) / 2.0
                peak = max(peak, vslow)
            if s >= S_STOP:
                break

            sv = v_ref(s, v_t)
            if USE_LINE:
                steer = LINE_STEER * ((sensorLeft.value == LINE) - (sensorRight.value == LINE))
            else:
                steer = KH * (dl - dr)                      # left wheel ahead -> steer left
            ref_l, ref_r = sv - steer, sv + steer

            el, er = ref_l - vl, ref_r - vr
            il = clamp(il + el * dt, -I_MAX, I_MAX)
            ir = clamp(ir + er * dt, -I_MAX, I_MAX)
            pl = clamp(ff(ref_l) + KP * el + KI * il, PWM_MIN, pwm_cap)
            pr = clamp(ff(ref_r) + KP * er + KI * ir, PWM_MIN, pwm_cap)
            set_wheels(pl, pr)
    finally:
        set_wheels(0, 0)

    time.sleep(0.6)
    a, b = wheel_cm()
    final = ((a - l0) + (b - r0)) / 2.0

    print("---- speed trial result ----")
    if t_in is not None and t_out is not None:
        mid = t_out - t_in
        exp = (S_MID_END - S_MID_START) / v_t
        print("Middle 200 cm: %.2f s | expected %.2f s | diff %+.2f s" % (mid, exp, mid - exp))
    else:
        print("Never reached the timed segment - check distance/odometer")
    print("Peak speed (0.5 s avg) in middle: %.1f cm/s (target %.1f)" % (peak, v_t))
    print("Stopped at %.1f cm (track ends at 300)" % final)


def main():
    try:
        if MODE == 'ff':
            print("Robot on a stand or 1.5 m of clear floor. Press the button.")
            wait_button()
            measure_ff()
            return
        v_t = TARGET_CMPS
        if v_t is None:
            v_t = float(input("Target speed (15-30 cm/s): "))
        print("Place robot at the track start, pointed straight. Press the button.")
        wait_button()
        run_speed_trial(v_t)
    except KeyboardInterrupt:
        print("\nExiting...")
    finally:
        set_wheels(0, 0)


if __name__ == "__main__":
    main()