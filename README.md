# CHEM501 Room air quality monitor

This is an arduino project that is aimed to create a functioning use for a sensor. The idea for this sensor was to create a monitor that logs temperature, humidity and eCO2 in a students room every 30 seconds.

## Equipment

- Arduino Nicla Sense ME (BME688 gas sensor, temperature, humidity)
- Arduino MKR WiFi 1010 (Wi-Fi, logging, alerts)
- ESLOV cable, power bank

## How the sensor works

1. The sensor measures the values
2. The MKR sends readings via google sheets using a google app script every 30 seconds
3. If the values go over a limit, the MKR will send a notification via ntfy
4. Python downloads the data and cleans it using pandas whilst also correcting for the sensor self heating and being slightly incorrect.
5. The python then also stores it using SQLite and plots it with matplotlib

## Features
- 4 self repair fail-safes plus the watchdog
- Magnus humidity correction and a one hour warm up sequence
- cleaning steps with two table SQL design and a kinetic fitting

## Noteworthy Files
- `NEW_Project_Code/NEW_Project_Code.ino` — Arduino sketch
- `google_sheets_script.gs` — receives readings and writes them to Google Sheets
- `CSV Import_Clean_SQL code.py` — download, clean, database and graphs
- `Actual vs Recorded Readings.xlsx` — thermometer calibration of the self-heating offset
- `graph_*.png` — output graphs
- `CO2_fit.py` — first-order decay fit and the window open vs shut comparison
- `data_clean.csv` — the cleaned readings, so the graphs can be reproduced

## Setup
Create `NEW_Project_Code/Secret_Wifi_Password.h` (Wi-Fi name, password, script ID, sheet key, ntfy topic) and `secrets_local.py` (script ID and key). These are not included for security.

## Requirements
1. Python modules and arduino libraries
   - Arduino IDE libraries: WiFiNINA, ArduinoHttpClient, Arduino_BHY2Host, Adafruit SleepyDog
   - Python: `pip install pandas numpy matplotlib scipy`
   - A google account and a constant 2.4 GHz internet to connect the board to sheets along with the ntfy app on your phone
3. Deploy app script through google sheets and link ntfy app id 

## Interesting findings
- eCO₂ was above 1000 ppm for about 33% of calibrated time over 15 days (highest day: 80% on 23 Nov).
- With the window shut, a first-order fit gave about 0.24 air changes per hour (half-life about 2.9 h).
- Sensor self-heating offset: 4.58 ± 0.17 °C in the bedroom vs 2.40 ± 0.13 °C in a ventilated teaching room.
- Real room temperature averaged 23.1 °C after correction.

## Author Contribution Statement
Group Members: Odinn Atherton and Joshua Oakes
Both: Planned the project and chose the sensors, collected and discussed findings and when issues cam up with the board
Odinn Atherton: Wrote cleaned Arduino Code, wrote python pandas cleaning code, set up App Scripts, ran individual thermometer offset, built SQlite database with a summary query, created graphs used in individual poster which are in the main folder
Josh Oakes: wrote Arduino code that ran with Odinn's being cleaner, created an email notification alert on App Script, ran individual thermometer offset, built SQlite database with summary query, created graphs used in poster
