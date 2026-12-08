# Two-sensor line follower with hall-triggered cargo release
from basehat import Button, LineFinder, IMUSensor
from buildhat import Motor
import time
import math

# Hardware
motorLeft = Motor('A')
motorRight = Motor('B')
motorCargo = Motor('D')
sensorLeft = LineFinder(18)
sensorRight = LineFinder(24)
button = Button(5)
IMU = IMUSensor()

# Settings (percent power, 0 to 100)
LINE = 1
FORWARD = 65
OUTER = 100
INNER = -90
LOOP_DELAY = 0.000002 # A very low loop delay is required

# Cargo release settings
MAG_TRIGGER = 250 
SETTLE_TIME = 1.0       
RELEASE_DEGREES = 85
RELEASE_SPEED = 100      
AFTER_RELEASE_PAUSE = 0.8

motorCargo.plimit(1)

CARGO = 'cube' #clynder; cube; cone
LOCATION = 1 # 1 is first, 2 is second, 3 is third

def drive(left, right):
    motorLeft.pwm(-left / 100)
    motorRight.pwm(right / 100)

def stop():
    motorLeft.pwm(0)
    motorRight.pwm(0)
    
def holdCargo():
    motorCargo.release = False
    motorCargo.run_for_degrees(1, speed=20, blocking=True)

def cylinderHoldCargo():
    motorCargo.pwm(1)


def freeCargo():
    motorCargo.release = True
    motorCargo.coast()

def turnRightLittle():
    drive(100, -90)
    time.sleep(2)
    stop()
    drive(100, 100)
    time.sleep(1)
    stop()


def releaseCargo():
    stop()
    time.sleep(SETTLE_TIME)
    motorCargo.run_for_degrees(-RELEASE_DEGREES, speed=RELEASE_SPEED, blocking=True)
    time.sleep(AFTER_RELEASE_PAUSE)
    motorCargo.run_for_degrees(RELEASE_DEGREES, speed=RELEASE_SPEED, blocking=True)

def main():
    running = False
    lastButton = 0
    armed = True
    magnetCounter = 0

    try:
        while True:
            #button handling logic
            b = button.value
            if b == 1 and lastButton == 0:
                running = not running
                if (CARGO == 'cylinder'):
                    cylinderHoldCargo()
                else:
                    holdCargo()
                if not running:
                    stop()
                    freeCargo()
                    magnetCounter = 0
                    
            lastButton = b

            if running:
                #magnet and cargo release logic
                magnetValue = IMU.getMag();
                
                if abs(magnetValue[2]) > MAG_TRIGGER and armed:
                    magnetCounter = magnetCounter + 1
                    time.sleep(2)
                    armed = False
                elif abs(magnetValue[2]) < (MAG_TRIGGER - 50):
                    armed = True
                    
                print(magnetValue[2])
            
                #line following logic
                left = sensorLeft.value == LINE
                right = sensorRight.value == LINE

                if (left and right) or (not left and not right):
                    drive(FORWARD, FORWARD)
                elif left:
                    drive(INNER, OUTER)
                elif right:
                    drive(OUTER, INNER)
                else:
                    drive(FORWARD, FORWARD)
               
               
                #zone detection logic
                if (LOCATION == 1):
                    if (magnetCounter == 1 and magnetValue[2] > MAG_TRIGGER):
                        turnRightLittle()
                    elif (magnetCounter == 2):
                        releaseCargo()
                        magnetCounter += 1
                elif (LOCATION == 2):
                    if (magnetCounter == 2 and magnetValue[2] > MAG_TRIGGER):
                        turnRightLittle()
                    elif (magnetCounter == 3):
                        releaseCargo()
                        magnetCounter += 1
                elif (LOCATION == 3):
                    if (magnetCounter == 3):
                        releaseCargo()
                        magnetCounter +=1
            
            print(magnetCounter)
                    
            time.sleep(LOOP_DELAY)

    except KeyboardInterrupt:
        print("\nExiting...")
    finally:
        stop()
        freeCargo()


if __name__ == "__main__":
    main()
