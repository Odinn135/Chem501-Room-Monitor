#include <WiFiNINA.h>
#include <ArduinoHttpClient.h>
#include <Arduino_BHY2Host.h>
#include <Adafruit_SleepyDog.h>
#include <math.h>
#include "Secret_Wifi_Password.h"

const char DEVICE_ID[] = "roomA";
const unsigned long LOG_INTERVAL_MS = 30UL * 1000UL;

//setting up alerts
const bool  DEMO_MODE = false;
const float TEMP_OFFSET = 4.6;

struct Limit {
  const char* name;
  const char* unit;
  float alertAt;   //warning at
  float clearAt;   //clears the warning
  const char* advice;
  bool active;   //checking if the alert is still on
  unsigned long lastAlertMs;
};

Limit co2Limit  = {"CO2",         "ppm", 1000, 900,  "Open the window.",                         false, 0};
Limit tempLimit = {"Temperature", "C",   25.0, 24.0, "Open the window or turn the heating down.", false, 0};
Limit humLimit  = {"Humidity",    "%",   60.0, 55.0, "Ventilate to avoid damp and mould.",        false, 0};

unsigned long realertMs = 30UL * 60UL * 1000UL;   // repeat an alert at most every 30 min

Sensor temperature(SENSOR_ID_TEMP);
Sensor humidity(SENSOR_ID_HUM);
SensorBSEC bsec(SENSOR_ID_BSEC);

WiFiSSLClient ssl;
unsigned long lastLog = 0;
int zeroCount = 0;

float lastT = -100;
float lastH = -100;
int sameCount = 0;
int failCount = 0;

void blink(int times, int ms) {
  for (int i = 0; i < times; i++) {
    digitalWrite(LED_BUILTIN, HIGH); delay(ms);
    digitalWrite(LED_BUILTIN, LOW);  delay(ms);
    Watchdog.reset();
  }
}

void restartBoard(const char* reason) {
  Serial.print("Restarting: ");
  Serial.println(reason);
  while (true);
}

void startSensors() {
  temperature.begin();
  humidity.begin();
  bsec.begin();
}

void connectWiFi() {
  if (WiFi.status() == WL_CONNECTED) return;
  digitalWrite(LED_BUILTIN, HIGH);
  for (int attempt = 0; attempt < 5 && WiFi.status() != WL_CONNECTED; attempt++) {
    Watchdog.reset();
    Serial.println("Connecting to Wi-Fi...");
    WiFi.begin(SECRET_SSID, SECRET_PASS);
    Watchdog.reset();
    delay(3000);
  }
  digitalWrite(LED_BUILTIN, LOW);
  Watchdog.reset();
}

bool sendToSheet(float t, float h, float co2, int acc) {
  Watchdog.reset();
  HttpClient http(ssl, "script.google.com", 443);
  http.setHttpResponseTimeout(8000);

  String path;
  path.reserve(250);
  path = String("/macros/s/") + SECRET_SCRIPT_ID + "/exec"
       + "?key="    + SECRET_SHEET_KEY
       + "&device=" + DEVICE_ID
       + "&temp="   + String(t, 2)
       + "&hum="    + String(h, 2)
       + "&co2="    + String(co2, 0)
       + "&acc="    + String(acc);

  http.get(path);
  int status = http.responseStatusCode();
  http.stop();
  Watchdog.reset();
  return status == 200 || status == 302;
}

bool sendAlert(const String& title, const String& msg, const char* priority, const char* tags) {
  Watchdog.reset();
  HttpClient http(ssl, "ntfy.sh", 443);
  http.setHttpResponseTimeout(8000);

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
  return status == 200;
}

void checkLimit(Limit& L, float value) {
  unsigned long now = millis();

  if (value >= L.alertAt) {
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

void setup() {
  Watchdog.enable(16000);

  pinMode(LED_BUILTIN, OUTPUT);
  Serial.begin(115200);
  unsigned long start = millis();
  while (!Serial && millis() - start < 3000);

  for (int i = 0; i < 10; i++) {
    delay(1000);
    Watchdog.reset();
  }

  BHY2Host.begin(false, NICLA_VIA_ESLOV);
  Watchdog.reset();
  startSensors();

  if (DEMO_MODE) {
    co2Limit.alertAt = 700;   co2Limit.clearAt = 650;
    humLimit.alertAt = 55;    humLimit.clearAt = 50;
    realertMs = 60UL * 1000UL;
  }

  connectWiFi();
  sendAlert("Room monitor has started", String(DEVICE_ID) + " is online and logging.", "low", "rocket");
  lastLog = millis();
}

void loop() {
  Watchdog.reset();
  BHY2Host.update();

  if (millis() - lastLog < LOG_INTERVAL_MS) return;
  lastLog += LOG_INTERVAL_MS;

  float t   = temperature.value();
  float h   = humidity.value();
  float co2 = bsec.co2_eq();
  int   acc = bsec.accuracy();

  Serial.print(t);   Serial.print(" C, ");
  Serial.print(h);   Serial.print(" %, ");
  Serial.print(co2); Serial.print(" ppm eCO2, accuracy ");
  Serial.println(acc);

  if (t == 0 || h == 0) {
    blink(2, 500);
    zeroCount++;
    Serial.println("No readings from Nicla - asking again");
    startSensors();
    if (zeroCount >= 10) restartBoard("no readings for 5 min"); 
    return;
  }
  zeroCount = 0;

  if (t == lastT && h == lastH) sameCount++;
  else sameCount = 0;
  lastT = t;
  lastH = h;
  if (sameCount >= 10) restartBoard("readings frozen for 5 min");

  connectWiFi();
  bool saved = sendToSheet(t, h, co2, acc);
  Serial.println(saved ? "Saved to sheet" : "Sheet upload failed");

  if (saved) {
    failCount = 0;
    blink(1, 150);
  } else {
    failCount++;
    blink(3, 100);

    if (failCount % 4 == 0) {
      Serial.println("Resetting Wi-Fi chip");
      WiFi.disconnect();
      WiFi.end();
      delay(1000);
      Watchdog.reset();
    }

    if (failCount >= 20) restartBoard("uploads failing for 10 min");
    return; //if there is no wifi there is no point in sending alerts
  }

  float tTrue = t - TEMP_OFFSET;
  float hTrue = min(100.0f, h * satVP(t) / satVP(tTrue));

  // skip temperature/humidity alerts for the first hour, while the board warms up
  bool warmedUp = millis() > 60UL * 60UL * 1000UL;
  if (warmedUp) {
    checkLimit(tempLimit, tTrue);
    checkLimit(humLimit, hTrue);
  }
  if (acc >= 1) checkLimit(co2Limit, co2);
}
