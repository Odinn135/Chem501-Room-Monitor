#include <WiFiNINA.h>
#include <ArduinoHttpClient.h>
#include <Arduino_BHY2Host.h>
#include <Adafruit_SleepyDog.h>
#include <math.h>
#include "Secret_Wifi_Password.h"
const float TEMP_OFFSET = 4.6; // calculated temp offset

const char DEVICE_ID[] = "roomA";
const unsigned long LOG_INTERVAL_MS = 30UL * 1000UL;

//setting up alerts

// list holding everything about one alert
struct Limit {
  const char* name;
  const char* unit;
  float alertAt;   //warning at
  float clearAt;   //clears the warning
  const char* advice;
  bool active;   //checking if the alert is still on
  unsigned long lastAlertMs;
};

//the three alerts and their values that it is set to for alerting and clearing the alert
// (with hysteresis to stop values going in and out and alerting over and over)
Limit co2Limit  = {"CO2", "ppm", 1000, 900, "Open the window.", false, 0};
Limit tempLimit = {"Temperature","C", 25.0, 24.0, "Open the window or turn the heating down.", false, 0};
Limit humLimit  = {"Humidity", "%", 60.0, 55.0, "Ventilate to avoid damp and mould.", false, 0};

unsigned long realertMs = 30UL * 60UL * 1000UL;   // repeat an alert at most every 30 min

//the big three sensors i want to sense
Sensor temperature(SENSOR_ID_TEMP);
Sensor humidity(SENSOR_ID_HUM);
SensorBSEC bsec(SENSOR_ID_BSEC);

WiFiSSLClient ssl; //connect to https
unsigned long lastLog = 0; //store when last reading was
int zeroCount = 0; //stored how many zeros we get in a row

//this block remembers the last reading for temp and humidity
//this is then stored in same count if they are repeats
float lastT = -100;
float lastH = -100;
int sameCount = 0;
int failCount = 0;

//forced restart after 16 seconds by the watchdog
void restartBoard(const char* reason) {
  Serial.print("Restarting: ");
  Serial.println(reason);
  while (true);
}

//asks nicla to start sending the sensors
void startSensors() {
  temperature.begin();
  humidity.begin();
  bsec.begin();
}

//try 5 times to connect to the wifi
void connectWiFi() {
  if (WiFi.status() == WL_CONNECTED) return; //if connected there is nothing to do
  for (int attempt = 0; attempt < 5 && WiFi.status() != WL_CONNECTED; attempt++) {
    Watchdog.reset();
    Serial.println("Connecting to Wi-Fi...");
    WiFi.begin(SECRET_SSID, SECRET_PASS);
    Watchdog.reset();
    delay(3000); //allows three seconds to connect
  }
  Watchdog.reset();
}

//sends a reading to google sheets and returns a true if it worked
bool sendToSheet(float t, float h, float co2, int acc) {
  Watchdog.reset();
  HttpClient http(ssl, "script.google.com", 443);
  http.setHttpResponseTimeout(8000); //gives up after 8 seconds

  //creates the web address with the id and the secret key and the reading
  String path;
  path.reserve(250);
  path = String("/macros/s/") + SECRET_SCRIPT_ID + "/exec"
       + "?key=" + SECRET_SHEET_KEY
       + "&device=" + DEVICE_ID
       + "&temp=" + String(t, 2)
       + "&hum=" + String(h, 2)
       + "&co2=" + String(co2, 0)
       + "&acc=" + String(acc);

  http.get(path); //send the reading!!!!
  int status = http.responseStatusCode();
  http.stop();
  Watchdog.reset();
  return status == 200 || status == 302; //status updates for wether teh reading got send or google is redirecting
}


//send a notification to my phone with ntfy app
bool sendAlert(const String& title, const String& msg, const char* priority, const char* tags) {
  Watchdog.reset();
  HttpClient http(ssl, "ntfy.sh", 443);
  http.setHttpResponseTimeout(8000);

  //list containing all the notification settings with the title, prio, emoji and the body of the message
  http.beginRequest();
  http.post(String("/") + SECRET_NTFY_TOPIC);
  http.sendHeader("Content-Type", "text/plain");
  http.sendHeader("Content-Length", (int)msg.length());
  http.sendHeader("Title", title.c_str());
  http.sendHeader("Priority", priority);
  http.sendHeader("Tags", tags);
  http.beginBody();
  http.print(msg);
  http.endRequest();

  int status = http.responseStatusCode();
  http.stop();
  Watchdog.reset();
  Serial.print("ntfy status: ");
  Serial.println(status);
  return status == 200; //returns this if the notification went through!
}

// this checks a reading vs its hysterisis value
//this means that if the alert has in fact been sent, it remembers if it is alerting and when the alert was last sent
void checkLimit(Limit& L, float value) {
  unsigned long now = millis();

  if (value >= L.alertAt) {
    //if its too high send alert or send again once 30 minutes have passed
    bool firstTime = !L.active;
    bool dueRepeat = L.active && (now - L.lastAlertMs >= realertMs);
    if (firstTime || dueRepeat) {
      String title = String(L.name) + " too high";
      String msg = String(L.name) + " is " + String(value, 1) + " " + L.unit
                 + " (limit " + String(L.alertAt, 0) + "). " + L.advice;
      if (sendAlert(title, msg, "high", "warning")) {
        L.active = true;
        L.lastAlertMs = now;
      }
    }
  } else if (L.active && value <= L.clearAt) {
    //only says its back to normal if it goes below the clear value
    String msg = String(L.name) + " is back to " + String(value, 1) + " " + L.unit + ".";
    if (sendAlert(String(L.name) + " back to normal", msg, "default", "white_check_mark")) {
      L.active = false;
    }
  }
}

// saturation vapour pressure (hPa), used to correct humidity for the temperature offset
float satVP(float T) {
  return 6.112 * exp(17.62 * T / (243.12 + T));
}

//runs when the board switches on
void setup() {
  Watchdog.enable(16000);
  
  Serial.begin(115200);

//waits for 10 seconds so nicla is ready (this fixed getting zeros when starting up originally)
  for (int i = 0; i < 10; i++) {
    delay(1000);
    Watchdog.reset();
  }

  BHY2Host.begin(false, NICLA_VIA_ESLOV);
  Watchdog.reset();
  startSensors();

  connectWiFi();
  //sends a notification to my phone to tell me the monitor has started
  sendAlert("Room monitor has started", String(DEVICE_ID) + " is online and logging.", "low", "rocket");
  lastLog = millis();
}

//loop to make it run foreva >:-)
void loop() {
  Watchdog.reset();
  BHY2Host.update();

  //if 30 secs pass, this runs based on timer being less than interval timer
  if (millis() - lastLog < LOG_INTERVAL_MS) return;
  lastLog += LOG_INTERVAL_MS;

  //takes the readings
  float t = temperature.value();
  float h = humidity.value();
  float co2 = bsec.co2_eq();
  int   acc = bsec.accuracy();

  //repair feature to check if zeros are being read and if it gets 10 in a row restart
  if (t == 0 || h == 0) {
    zeroCount++;
    Serial.println("No readings from Nicla - asking again");
    startSensors();
    if (zeroCount >= 10) restartBoard("no readings for 5 min"); 
    return;
  }
  zeroCount = 0;

  //another repair feature to check if the same readings are being taken over and over meaning it froze and restarts
  if (t == lastT && h == lastH) sameCount++;
  else sameCount = 0;
  lastT = t;
  lastH = h;
  if (sameCount >= 10) restartBoard("readings frozen for 5 min");

  //send to the google sheets
  connectWiFi();
  bool saved = sendToSheet(t, h, co2, acc);
  Serial.println(saved ? "Saved to sheet" : "Sheet upload failed");

  if (saved) {
    failCount = 0; //if this runs it resets the fail counter
  } else {
    failCount++;

    //another another self repair where if it fails to upload 4 times the wifi board will dc and rc
    if (failCount % 4 == 0) {
      Serial.println("Resetting Wi-Fi chip");
      WiFi.disconnect();
      WiFi.end();
      delay(1000);
      Watchdog.reset();
    }

    // if the fail count goes over 19 the whole thing just restarts
    if (failCount >= 20) restartBoard("uploads failing for 10 min");
    return; //if there is no wifi there is no point in sending alerts
  }

  //correct for the board heating itself with temp and humidity
  float tTrue = t - TEMP_OFFSET;
  float hTrue = min(100.0f, h * satVP(t) / satVP(tTrue));

  // skip the temp/hum for first hour as the sensor warms up since all readings want to have similar run conditions
  bool warmedUp = millis() > 60UL * 60UL * 1000UL;
  if (warmedUp) {
    checkLimit(tempLimit, tTrue);
    checkLimit(humLimit, hTrue);
  }
  //eCO2 only alerts when the sensor has started calibrating and isn't at 0
  if (acc >= 1) checkLimit(co2Limit, co2);
}
