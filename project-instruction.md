# ระบบตรวจสอบสภาพแวดล้อมพร้อมทำงาน: คู่มือฉบับสมบูรณ์ (ไม่มีพัดลม)

## 0. ภาพรวม

```
เซนเซอร์ ─► ESP32-S3 ──Wi-Fi / MQTT──► Raspberry Pi 5 ──HTTP API──► Laptop (Database)
servo, LED ◄─ คำสั่ง ◄──────────────  ├ monitor.py (ตัดสินสถานะ + buzzer)
                                       ├ eye_monitor.py (กล้อง + โมเดลตา)
                                       └ uploader.py (ส่งข้อมูลไป laptop)
```

**อะไรรันที่ไหน**

| ไฟล์ | รันที่ | หน้าที่ |
|---|---|---|
| `esp32_node.ino` | **ESP32** (อัปโหลดจาก Arduino IDE) | อ่านเซนเซอร์, ส่ง MQTT, รับคำสั่ง (LED, servo) |
| Mosquitto | **Pi** | MQTT broker |
| `monitor.py` | **Pi** | ตัดสิน OK/WARNING/NOT OK, สั่ง LED, ร้อง buzzer |
| `eye_monitor.py` | **Pi** | ใช้กล้อง + โมเดล ONNX ตรวจตาเปิด/ปิด ตรวจความง่วง |
| `uploader.py` | **Pi** | รับข้อมูลจาก MQTT ส่งไปเก็บที่ laptop |
| `server.py` | **Laptop** | API + ฐานข้อมูล SQLite |

**การตอบสนองต่อสถานะ:** OK = LED เขียว, WARNING = LED เหลือง, NOT OK = LED แดง + buzzer + ถ่ายภาพ ส่วน servo ใช้ล็อก/ปลดล็อกฝาด้วยคำสั่งแยกต่างหาก ไม่ผูกกับสถานะ

## 1. อุปกรณ์และแผนผังขา

| อุปกรณ์ | ต่อกับ | ไฟ |
|---|---|---|
| KY-015 (DHT11) | ESP32 GPIO6 | 3V3 |
| KY-018 (แสง) | ESP32 GPIO5 | 3V3 |
| MQ135 | ESP32 GPIO4 | 3V3 |
| HY-SRF05 | ESP32 GPIO7 (TRIG), GPIO15 (ECHO ผ่านตัวแบ่งแรงดัน) | 5V |
| KY-032 | ESP32 GPIO8 | 3V3 |
| Servo | ESP32 GPIO9 | 5V |
| KY-006 buzzer | Pi GPIO18 | – |
| กล้อง | Pi ช่อง CSI | – |

## 2. การต่อสายทีละอุปกรณ์

ปิดไฟทุกอย่างก่อนต่อสาย และให้ **GND ทุกชิ้นต่อร่วมกัน**

### 2.1 ESP32-S3
- จ่ายไฟและอัปโหลดผ่านพอร์ต USB-C ที่เขียนว่า **UART**
- หาขา **3V3**, **5V**, **GND** จากตัวหนังสือบนบอร์ด

### 2.2 KY-015 (DHT11: อุณหภูมิ/ความชื้น)
| ขาโมดูล | ESP32 |
|---|---|
| S | GPIO6 |
| กลาง | 3V3 |
| - | GND |

### 2.3 KY-018 (แสง)
| ขาโมดูล | ESP32 |
|---|---|
| S | GPIO5 |
| กลาง | 3V3 |
| - | GND |

### 2.4 MQ135 (คุณภาพอากาศ)
| ขาโมดูล | ESP32 |
|---|---|
| VCC | **3V3** |
| GND | GND |
| AO | GPIO4 (ต่อตรง ไม่ต้องมีตัวต้านทาน) |

- จ่าย 3.3V เพื่อให้ AO ไม่เกิน 3.3V (ปลอดภัยกับ ESP32) ค่าจะอ่อนกว่าแบบ 5V แต่เหมาะกับการดูการเปลี่ยนแปลง
- ต้อง warm-up 3-5 นาที และห้ามแตะฝาโลหะตอนเปิดไฟ (ร้อน)

### 2.5 HY-SRF05 (ultrasonic)
| ขาโมดูล | ESP32 |
|---|---|
| VCC | 5V |
| TRIG | GPIO7 |
| ECHO | **1kΩ → GPIO15 → 2kΩ → GND** |
| OUT | **ไม่ต่อ** |
| GND | GND |

⚠️ ECHO เป็นสัญญาณ 5V ขา ESP32 ไม่ทนแรงดันนี้ จึงต้องมีตัวแบ่งแรงดัน (ต่อ ECHO ผ่านตัวต้านทาน 1kΩ ไปที่ GPIO15 และจาก GPIO15 ต่อ 2kΩ ลง GND)

### 2.6 KY-032 (อินฟราเรดตรวจสิ่งกีดขวาง)
| ขาโมดูล | ESP32 |
|---|---|
| GND | GND |
| + | **3V3** |
| Out | GPIO8 |
| EN | ปล่อยไว้ ใส่จัมเปอร์ที่มาให้คาไว้ |

- ตรวจชื่อขาจากตัวหนังสือบนบอร์ด ลำดับอาจต่างกันตามผู้ผลิต
- **จ่าย 3.3V เท่านั้น** ถ้าจ่าย 5V ขา Out จะเป็น 5V ซึ่ง ESP32 ไม่ทน
- Out เป็น active LOW: เจอสิ่งกีดขวาง = LOW และ LED บนโมดูลติด
- ตัวต้านทานปรับค่าตัวที่คุมระยะ (ราว 2-40 ซม.) ปรับจนไฟติดที่ระยะที่ต้องการ อีกตัวคือความถี่ ปล่อยตามค่าโรงงาน

### 2.7 Servo (ล็อก/ปลดล็อกฝา)
| สาย servo | ต่อกับ |
|---|---|
| น้ำตาล/ดำ (GND) | GND |
| แดง (VCC) | 5V |
| ส้ม/เหลือง (signal) | GPIO9 |

- ตัวเก็บประจุ **100-470 µF** คร่อม 5V-GND ใกล้ servo (ขายาว = +) แนะนำให้ใส่ ถ้า ESP32 รีเซ็ตหรือ Wi-Fi หลุดตอน servo ขยับ ก็ต้องมี
- โหลด 5V ของ ESP32 เหลือแค่ HY-SRF05 กับ servo ปกติใช้ขา 5V ของบอร์ดได้เลย ถ้ายังรีเซ็ต ให้ใช้แหล่งจ่าย 5V แยกแล้วต่อ GND ร่วมกับ ESP32
- กำหนดให้ **0° = ล็อก, 90° = ปลดล็อก** (ESP32 รีบูตแล้วจะล็อกเอง)
- อย่าให้ servo ดันตัวล็อกจนตึงค้างตลอด จะหึ่ง ร้อน และอายุสั้น ปรับให้มีระยะเผื่อเล็กน้อย และใช้รุ่นโลหะ (MG90S) ถ้าตัวล็อกรับแรง

### 2.8 บน Raspberry Pi 5
| อุปกรณ์ | การต่อ |
|---|---|
| KY-006 buzzer | S → GPIO18 (ขา 12), - → GND (ขา 14), ขากลางไม่ต่อ |
| กล้อง | ช่อง CSI ตอนปิดเครื่อง (Pi 5 ใช้ขั้วต่อ 22-pin เล็ก กล้องรุ่นเก่าต้องใช้สายแปลง) |

## 3. ตั้งค่า Raspberry Pi

```bash
sudo apt update
sudo apt install -y mosquitto mosquitto-clients python3-opencv

# สร้างผู้ใช้ MQTT (จะถามรหัสผ่าน จดไว้)
sudo mosquitto_passwd -c /etc/mosquitto/passwd esp32
sudo mosquitto_passwd /etc/mosquitto/passwd pi
sudo chown mosquitto:mosquitto /etc/mosquitto/passwd
sudo chmod 640 /etc/mosquitto/passwd

sudo nano /etc/mosquitto/conf.d/lab.conf
```

ใส่ใน `lab.conf` (3 บรรทัดนี้เท่านั้น):

```
listener 1883
allow_anonymous false
password_file /etc/mosquitto/passwd
```

```bash
sudo systemctl enable --now mosquitto
systemctl status mosquitto          # ต้องเป็น active (running)
hostname -I                         # จด IP ของ Pi

# Python environment (ใช้กับทุกสคริปต์บน Pi)
python3 -m venv --system-site-packages ~/sensor-env
source ~/sensor-env/bin/activate
pip install paho-mqtt onnxruntime requests

# ทดสอบกล้อง (ต้องเห็นภาพ preview หรือไม่มี error)
rpicam-hello --timeout 3000
```

ถ้าขึ้น error เรื่อง numpy ตอนรัน: `pip install "numpy<2"`

**ก๊อปไฟล์โมเดลไปที่ Pi** (รันบนคอมของคุณ ชื่อไฟล์ตามจริง):
```bash
scp eye_model.onnx YOUR_USER@<IP_ของ_Pi>:~/
```

**ล้างข้อความเก่าที่อาจค้างอยู่ใน broker** (ทำครั้งเดียว กัน servo ขยับเองตอน ESP32 เชื่อมต่อ และเก็บกวาดข้อความพัดลมที่เลิกใช้):
```bash
mosquitto_pub -u pi -P PI_PASSWORD -t esp32/cmd/servo -r -n
mosquitto_pub -u pi -P PI_PASSWORD -t esp32/cmd/fan -r -n
```

## 4. โค้ด ESP32: `esp32_node.ino`

**ตั้งค่า Arduino IDE**
- ติดตั้ง **esp32 by Espressif** (Boards Manager, ต้องเป็น core 3.x)
- ติดตั้งไลบรารี (Library Manager): **DHT sensor library** (Adafruit, พร้อม Adafruit Unified Sensor), **PubSubClient**, **ESP32Servo**
- Board: **ESP32S3 Dev Module** / PSRAM: **OPI PSRAM** / Flash: **16MB** / USB CDC On Boot: **Disabled**
- อัปโหลดผ่านพอร์ต USB-C ที่เขียนว่า **UART**

```cpp
#include <WiFi.h>
#include <PubSubClient.h>
#include <DHT.h>
#include <ESP32Servo.h>

// ================= ตั้งค่า =================
const char* WIFI_SSID = "YOUR_WIFI";           // ต้องเป็น 2.4 GHz
const char* WIFI_PASS = "YOUR_WIFI_PASSWORD";  // เครือข่ายไม่มีรหัส: ใส่ ""
const char* MQTT_HOST = "192.168.1.50";        // IP ของ Pi (hostname -I)
const int   MQTT_PORT = 1883;
const char* MQTT_USER = "esp32";
const char* MQTT_PASS = "ESP32_PASSWORD";

// ================= ขา =================
#define DHTPIN    6    // KY-015 (S)
#define DHTTYPE   DHT11
#define TRIG      7    // HY-SRF05 TRIG
#define ECHO      15   // HY-SRF05 ECHO (ผ่านตัวแบ่งแรงดัน 1k/2k)
#define GAS_PIN   4    // MQ135 AO
#define LDR_PIN   5    // KY-018 S
#define OBS_PIN   8    // KY-032 Out (LOW = เจอสิ่งกีดขวาง)
#define SERVO_PIN 9    // Servo signal

#define LOCK_ANGLE   0
#define UNLOCK_ANGLE 90

DHT dht(DHTPIN, DHTTYPE);
WiFiClient net;
PubSubClient mqtt(net);
Servo servo;

unsigned long interval = 2000;
unsigned long lastSend = 0;
unsigned long lastTry  = 0;

// ================= ultrasonic =================
float readDistanceCm() {
  digitalWrite(TRIG, LOW);  delayMicroseconds(2);
  digitalWrite(TRIG, HIGH); delayMicroseconds(10);
  digitalWrite(TRIG, LOW);
  long t = pulseIn(ECHO, HIGH, 30000);
  return t ? t * 0.0343 / 2 : -1;
}

// ================= รับคำสั่งจาก Pi =================
void onMessage(char* topic, byte* payload, unsigned int len) {
  String t = topic, p;
  for (unsigned int i = 0; i < len; i++) p += (char)payload[i];
  Serial.print("CMD "); Serial.print(t); Serial.print(" = "); Serial.println(p);

  if (t == "esp32/cmd/led") {
    if (p == "red")         neopixelWrite(RGB_BUILTIN, 40, 0, 0);
    else if (p == "yellow") neopixelWrite(RGB_BUILTIN, 40, 25, 0);
    else if (p == "green")  neopixelWrite(RGB_BUILTIN, 0, 40, 0);
    else                    neopixelWrite(RGB_BUILTIN, 0, 0, 0);
  } else if (t == "esp32/cmd/servo") {          // สั่งเป็นมุม 0-180
    servo.write(constrain(p.toInt(), 0, 180));
  } else if (t == "esp32/cmd/lock") {           // "lock" / "unlock"
    servo.write(p == "unlock" ? UNLOCK_ANGLE : LOCK_ANGLE);
  } else if (t == "esp32/cmd/interval") {
    interval = constrain(p.toInt(), 500, 60000);
  }
}

// ================= เชื่อมต่อ MQTT (ไม่ค้าง) =================
bool tryConnectMqtt() {
  Serial.print("MQTT -> "); Serial.print(MQTT_HOST); Serial.print(" ... ");
  if (mqtt.connect("esp32-s3", MQTT_USER, MQTT_PASS,
                   "esp32/status", 1, true, "offline")) {
    Serial.println("connected");
    mqtt.publish("esp32/status", "online", true);
    mqtt.subscribe("esp32/cmd/#");
    return true;
  }
  Serial.print("FAILED rc="); Serial.println(mqtt.state());
  return false;
}

// ================= เชื่อมต่อ Wi-Fi =================
void connectWifi() {
  WiFi.mode(WIFI_STA);
  if (strlen(WIFI_PASS) == 0) {
    WiFi.setMinSecurity(WIFI_AUTH_OPEN);   // อนุญาตเครือข่ายไม่มีรหัส
    WiFi.begin(WIFI_SSID);
  } else {
    WiFi.begin(WIFI_SSID, WIFI_PASS);
  }
  Serial.print("WiFi ");
  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED) {
    delay(500); Serial.print(".");
    if (millis() - start > 20000) {
      Serial.println(" timeout, restarting");
      ESP.restart();
    }
  }
  Serial.print(" connected, IP: "); Serial.println(WiFi.localIP());
}

// ================= setup / loop =================
void setup() {
  Serial.begin(115200);

  dht.begin();
  pinMode(TRIG, OUTPUT);
  pinMode(ECHO, INPUT);
  pinMode(OBS_PIN, INPUT);
  servo.setPeriodHertz(50);
  servo.attach(SERVO_PIN, 500, 2400);
  servo.write(LOCK_ANGLE);                 // เปิดเครื่อง = ล็อก
  analogReadResolution(12);                // 0-4095

  connectWifi();

  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setSocketTimeout(5);
  mqtt.setCallback(onMessage);
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    WiFi.reconnect();
    delay(1000);
    return;
  }

  if (!mqtt.connected() && millis() - lastTry > 5000) {
    lastTry = millis();
    tryConnectMqtt();
  }
  mqtt.loop();

  if (millis() - lastSend >= interval) {
    lastSend = millis();
    float t = dht.readTemperature();
    float h = dht.readHumidity();
    String msg = "{\"temp\":" + String(isnan(t) ? -1 : t, 1) +
                 ",\"hum\":" + String(isnan(h) ? -1 : h, 1) +
                 ",\"gas\":" + analogRead(GAS_PIN) +
                 ",\"light\":" + analogRead(LDR_PIN) +
                 ",\"dist\":" + String(readDistanceCm(), 1) +
                 ",\"obs\":" + String(digitalRead(OBS_PIN) == LOW ? 1 : 0) + "}";
    Serial.println(msg);                          // แสดงเสมอ แม้ MQTT ยังไม่ต่อ
    if (mqtt.connected()) mqtt.publish("esp32/sensors", msg.c_str());
  }
}
```

- ถ้า `RGB_BUILTIN` คอมไพล์ไม่ผ่าน ให้แทนด้วย `48` (บางบอร์ดใช้ `38`)
- ถ้า `obs` กลับด้าน (ไม่มีอะไรขวางแต่ได้ 1) ให้เปลี่ยน `== LOW` เป็น `== HIGH`

## 5. โค้ด Pi: `monitor.py`

รันที่ Pi วางที่ `~/monitor.py` ถือ buzzer และตัดสินสถานะ (ไม่ใช้กล้อง)

```python
import json, time
from collections import deque
import paho.mqtt.client as mqtt
from gpiozero import PWMOutputDevice

MQTT_USER, MQTT_PASS = "pi", "PI_PASSWORD"

# ---- ปรับตามค่าจริง (ดูหัวข้อ 11) ----
GAS_BASE   = 1500      # ค่า MQ135 ในอากาศสะอาดหลัง warm-up
DARK_BELOW = 500       # ค่า KY-018 ที่ถือว่ามืด
PRESENT_CM = 150       # ใกล้กว่านี้ = มีคนอยู่ที่โต๊ะ

NAMES = ["OK", "WARNING", "NOT OK"]
LED   = ["green", "yellow", "red"]

buzzer = PWMOutputDevice(18, frequency=1000, initial_value=0)

recent = deque(maxlen=3)    # ต้องได้ผลเหมือนกัน 3 ครั้งติด กันสถานะกระพริบ
current = -1                # -1 = ยังไม่เคยตัดสิน ให้ publish สถานะแรกเสมอ

def beep(freq=1000, dur=0.3):
    buzzer.frequency = freq
    buzzer.value = 0.5
    time.sleep(dur)
    buzzer.value = 0

def evaluate(d):
    level, issues = 0, []
    def bump(lv, name):
        nonlocal level
        level = max(level, lv)
        issues.append(name)

    t, h, g = d["temp"], d["hum"], d["gas"]
    if t >= 0:
        if t > 35 or t < 15:   bump(2, "temp")
        elif t > 30 or t < 18: bump(1, "temp")
    if h >= 0:
        if h > 85:   bump(2, "humidity")
        elif h > 70: bump(1, "humidity")
    if g > GAS_BASE + 800:   bump(2, "air")
    elif g > GAS_BASE + 300: bump(1, "air")
    if d["light"] < DARK_BELOW:   # ถ้าบอร์ดค่ากลับด้าน ให้สลับเป็น >
        bump(1, "light")
    return level, issues

def on_connect(c, userdata, flags, rc, properties):
    print("Connected to broker:", rc)
    c.subscribe([("esp32/sensors", 0), ("esp32/status", 1), ("pi/eyes", 0)])

def on_message(c, userdata, msg):
    global current

    if msg.topic == "pi/eyes":                 # ง่วงจากโมเดลตา -> เสียงสูง
        try:
            if json.loads(msg.payload).get("drowsy"):
                beep(1500, 0.6)
        except ValueError:
            pass
        return
    if msg.topic == "esp32/status":
        print("ESP32 is", msg.payload.decode())
        return
    try:
        d = json.loads(msg.payload)
    except ValueError:
        return

    level, issues = evaluate(d)
    present = 0 < d["dist"] < PRESENT_CM
    recent.append(level)
    print(d, NAMES[level], issues,
          "| person present" if present else "",
          "| OBSTACLE" if d.get("obs") else "")

    # เปลี่ยนสถานะเมื่อได้ผลเหมือนกัน 3 ครั้งติด
    if len(recent) == 3 and len(set(recent)) == 1 and recent[0] != current:
        current = recent[0]
        c.publish("esp32/cmd/led", LED[current], retain=True)
        c.publish("pi/status",
                  json.dumps({"status": NAMES[current], "issues": issues}),
                  retain=True)

    if current == 2:
        beep()

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.username_pw_set(MQTT_USER, MQTT_PASS)
client.on_connect = on_connect
client.on_message = on_message
client.connect("localhost", 1883)

try:
    client.loop_forever()
finally:
    buzzer.off()
```

## 6. โค้ด Pi: `eye_monitor.py`

รันที่ Pi วางที่ `~/eye_monitor.py` ถือกล้อง ใช้โมเดล `.onnx` (ไม่ต้องใช้ไฟล์ `.pt` บน Pi และไม่ต้องติดตั้ง PyTorch)

**ตรวจ input/output ของโมเดลก่อน:**
```python
import onnxruntime as ort
s = ort.InferenceSession("eye_model.onnx", providers=["CPUExecutionProvider"])
for i in s.get_inputs():  print("IN ", i.name, i.shape, i.type)
for o in s.get_outputs(): print("OUT", o.name, o.shape, o.type)
```
ถ้าเป็น classifier (OUT `[1,2]` หรือ `[1,1]`) ใช้โค้ดนี้ได้ ถ้า OUT เป็นรูปร่างแบบ detector (เช่น `[1,N,6]`) ส่งผลมาให้ผมดู

**ค่าในส่วน "ต้องตรงกับตอนเทรน" ต้องตรวจเทียบกับโค้ดเทรนของคุณ** ไม่เช่นนั้นผลจะผิดโดยไม่มี error

```python
import json, os, sys, time
from collections import deque

import cv2
import numpy as np
import onnxruntime as ort
import paho.mqtt.client as mqtt
from picamera2 import Picamera2

# ================= ตั้งค่า =================
MODEL_PATH = "/home/YOUR_USER/eye_model.onnx"
MQTT_USER, MQTT_PASS = "pi", "PI_PASSWORD"

# ---- ต้องตรงกับตอนเทรน! ----
TRAIN_RGB = True               # เทรนด้วยภาพ RGB (False = BGR)
SCALE = 1 / 255.0              # แปลงพิกเซลเป็น 0-1 (ถ้าเทรนด้วย 0-255 ใส่ 1.0)
MEAN, STD = None, None         # เช่น (0.485,0.456,0.406), (0.229,0.224,0.225)
CLOSED_INDEX = 0               # โมเดล 2 คลาส: index ของคลาส "closed"
SINGLE_OUTPUT_IS_CLOSED = True # โมเดลเอาต์พุตเดียว: ค่าสูง = ตาปิด?

# ---- เกณฑ์ตัดสิน (ปรับได้) ----
CLOSED_THRESHOLD = 0.5
CLOSED_SECONDS = 1.5           # หลับตาต่อเนื่องเกินนี้ = ง่วง (กะพริบปกติ < 0.5 วินาที)
PERCLOS_LIMIT = 0.25           # สัดส่วนเวลาที่ตาปิดใน 30 วินาทีล่าสุด
WINDOW_SECONDS = 30

# ================= โหลดโมเดล =================
sess = ort.InferenceSession(MODEL_PATH, providers=["CPUExecutionProvider"])
inp = sess.get_inputs()[0]
shape = inp.shape

def dim(v, default):
    return v if isinstance(v, int) else default

if len(shape) == 4 and shape[1] in (1, 3):          # NCHW
    NCHW, C, H, W = True, shape[1], dim(shape[2], 64), dim(shape[3], 64)
else:                                                # NHWC
    NCHW, C, H, W = False, dim(shape[3], 3), dim(shape[1], 64), dim(shape[2], 64)
print(f"Model input: {'NCHW' if NCHW else 'NHWC'}, {C} channel, {W}x{H}")

def preprocess(img_bgr):
    img = cv2.resize(img_bgr, (W, H))
    if C == 1:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)[..., None]
    elif TRAIN_RGB:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    x = img.astype(np.float32) * SCALE
    if MEAN is not None:
        x = (x - np.array(MEAN, np.float32)) / np.array(STD, np.float32)
    if NCHW:
        x = np.transpose(x, (2, 0, 1))
    return x[None].astype(np.float32)

def p_closed(img_bgr):
    out = sess.run(None, {inp.name: preprocess(img_bgr)})[0].reshape(-1)
    if out.size >= 2:
        if out.min() >= 0 and abs(out.sum() - 1) < 1e-3:   # เป็น probability อยู่แล้ว
            probs = out
        else:                                               # logits -> softmax
            e = np.exp(out - out.max())
            probs = e / e.sum()
        return float(probs[CLOSED_INDEX])
    v = float(out[0])
    if not 0.0 <= v <= 1.0:                                 # logit -> sigmoid
        v = 1 / (1 + np.exp(-v))
    return v if SINGLE_OUTPUT_IS_CLOSED else 1 - v

# โหมดทดสอบ: python3 eye_monitor.py --image eye.jpg
if len(sys.argv) == 3 and sys.argv[1] == "--image":
    print("p_closed =", p_closed(cv2.imread(sys.argv[2])))
    sys.exit()

# ================= ตรวจใบหน้า =================
def find_cascade():
    dirs = [getattr(getattr(cv2, "data", None), "haarcascades", None),
            "/usr/share/opencv4/haarcascades/"]
    for d in dirs:
        if d and os.path.exists(d + "haarcascade_frontalface_default.xml"):
            return d + "haarcascade_frontalface_default.xml"
    raise FileNotFoundError("haarcascade_frontalface_default.xml not found")

face_cascade = cv2.CascadeClassifier(find_cascade())

def detect_face(frame_bgr):
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(gray, (320, 240))                    # ลดภาพให้เร็วขึ้น
    faces = face_cascade.detectMultiScale(small, 1.2, 5, minSize=(40, 40))
    if len(faces) == 0:
        return None
    x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
    return int(x * 2), int(y * 2), int(w * 2), int(h * 2)

# ตัดตาจากสัดส่วนใบหน้า (ไม่ตรวจตาโดยตรง เพราะตอนหลับตา detector มักหาตาไม่เจอ)
EYE_REGIONS = [(0.12, 0.22, 0.46, 0.50), (0.54, 0.22, 0.88, 0.50)]  # x1,y1,x2,y2

def eye_crops(frame, face):
    x, y, w, h = face
    crops = []
    for x1, y1, x2, y2 in EYE_REGIONS:
        c = frame[y + int(y1 * h): y + int(y2 * h), x + int(x1 * w): x + int(x2 * w)]
        if c.size:
            crops.append(c)
    return crops

# ================= MQTT =================
snap_requested = False

def on_connect(c, userdata, flags, rc, properties):
    print("MQTT connected:", rc)
    c.subscribe("pi/status")

def on_message(c, userdata, msg):
    global snap_requested
    try:
        if json.loads(msg.payload).get("status") == "NOT OK":
            snap_requested = True          # ถ่ายภาพเมื่อสภาพแวดล้อมแย่
    except ValueError:
        pass

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.username_pw_set(MQTT_USER, MQTT_PASS)
client.on_connect, client.on_message = on_connect, on_message
client.connect("localhost", 1883)
client.loop_start()

# ================= กล้อง =================
cam = Picamera2()
cam.configure(cam.create_video_configuration(
    main={"size": (640, 480), "format": "RGB888"}))   # array ที่ได้เป็นลำดับ BGR พร้อมใช้กับ OpenCV
cam.start()

history = deque()           # (เวลา, ตาปิดไหม)
closed_since = None
last_pub = last_snap = 0
debug_saved = False

try:
    while True:
        frame = cam.capture_array()
        now = time.time()
        face = detect_face(frame)

        state, pc, drowsy = "no_face", 0.0, False
        perclos, closed_for = 0.0, 0.0

        if face is not None:
            crops = eye_crops(frame, face)
            if crops:
                if not debug_saved:                       # บันทึกภาพตาไว้เช็คตำแหน่งครั้งแรก
                    for i, c in enumerate(crops):
                        cv2.imwrite(f"debug_eye{i}.jpg", c)
                    debug_saved = True
                pc = float(np.mean([p_closed(c) for c in crops]))
                closed = pc > CLOSED_THRESHOLD
                state = "closed" if closed else "open"

                history.append((now, closed))
                while history and now - history[0][0] > WINDOW_SECONDS:
                    history.popleft()
                if closed:
                    closed_since = closed_since or now
                else:
                    closed_since = None
                closed_for = now - closed_since if closed_since else 0.0
                if len(history) >= 15:
                    perclos = sum(c for _, c in history) / len(history)
                drowsy = closed_for >= CLOSED_SECONDS or perclos >= PERCLOS_LIMIT
        else:
            closed_since = None

        if now - last_pub >= 1.0:
            last_pub = now
            payload = {"state": state, "p_closed": round(pc, 2),
                       "perclos": round(perclos, 2), "drowsy": drowsy}
            client.publish("pi/eyes", json.dumps(payload))
            print(payload)

        if snap_requested and now - last_snap > 30:
            cv2.imwrite(f"alert_{int(now)}.jpg", frame)
            last_snap, snap_requested = now, False
finally:
    cam.stop()
    client.loop_stop()
```

## 7. โค้ด Pi: `uploader.py`

รันที่ Pi วางที่ `~/uploader.py` รับข้อมูลจาก MQTT เก็บคิวในเครื่อง แล้วส่งไป laptop ถ้า laptop ปิดอยู่ ข้อมูลจะไม่หาย

```python
import json, sqlite3, threading, time
import paho.mqtt.client as mqtt
import requests

API_URL = "http://192.168.1.20:8000"     # IP ของ laptop
API_KEY = "change-me"                    # ต้องตรงกับ server.py
MQTT_USER, MQTT_PASS = "pi", "PI_PASSWORD"
BATCH_SECONDS = 10

db = sqlite3.connect("outbox.db", check_same_thread=False)
db.execute("""CREATE TABLE IF NOT EXISTS outbox(
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, body TEXT)""")
lock = threading.Lock()
status = "UNKNOWN"

def enqueue(kind, body):
    with lock:
        db.execute("INSERT INTO outbox(kind, body) VALUES(?,?)", (kind, json.dumps(body)))
        db.commit()

def on_connect(c, userdata, flags, rc, properties):
    print("MQTT connected:", rc)
    c.subscribe([("esp32/sensors", 0), ("pi/status", 0), ("pi/eyes", 0)])

def on_message(c, userdata, msg):
    global status
    try:
        d = json.loads(msg.payload)
    except ValueError:
        return
    if msg.topic == "esp32/sensors":
        d.update(ts=time.time(), status=status)
        enqueue("readings", d)
    elif msg.topic == "pi/status":
        status = d.get("status", status)
    elif msg.topic == "pi/eyes":
        d["ts"] = time.time()
        enqueue("eyes", d)

def sender():
    while True:
        time.sleep(BATCH_SECONDS)
        for kind in ("readings", "eyes"):
            while True:                                   # ส่งจนคิวหมด
                with lock:
                    rows = db.execute(
                        "SELECT id, body FROM outbox WHERE kind=? ORDER BY id LIMIT 200",
                        (kind,)).fetchall()
                if not rows:
                    break
                try:
                    r = requests.post(f"{API_URL}/api/{kind}",
                                      json=[json.loads(b) for _, b in rows],
                                      headers={"X-API-Key": API_KEY}, timeout=5)
                    r.raise_for_status()
                except requests.RequestException as e:
                    print("upload failed, will retry:", e)
                    break
                with lock:
                    db.execute("DELETE FROM outbox WHERE kind=? AND id<=?",
                               (kind, rows[-1][0]))
                    db.commit()
                print(f"uploaded {len(rows)} {kind}")

threading.Thread(target=sender, daemon=True).start()

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.username_pw_set(MQTT_USER, MQTT_PASS)
client.on_connect, client.on_message = on_connect, on_message
client.connect("localhost", 1883)
client.loop_forever()
```

## 8. โค้ด Laptop: `server.py`

รันที่ **laptop** (ไม่ใช่ Pi)

```bash
pip install fastapi uvicorn
```

```python
import sqlite3
from typing import List
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

API_KEY = "change-me"        # ต้องตรงกับ uploader.py
DB = "env.db"
app = FastAPI()

def conn():
    c = sqlite3.connect(DB)
    c.execute("""CREATE TABLE IF NOT EXISTS readings(
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, temp REAL, hum REAL,
        gas INTEGER, light INTEGER, dist REAL, status TEXT, obs INTEGER)""")
    c.execute("""CREATE TABLE IF NOT EXISTS eyes(
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, state TEXT,
        p_closed REAL, perclos REAL, drowsy INTEGER)""")
    return c

def auth(x_api_key: str = Header(...)):
    if x_api_key != API_KEY:
        raise HTTPException(401, "bad api key")

class Reading(BaseModel):
    ts: float
    temp: float
    hum: float
    gas: int
    light: int
    dist: float
    status: str = "UNKNOWN"
    obs: int = 0

class Eye(BaseModel):
    ts: float
    state: str
    p_closed: float
    perclos: float
    drowsy: bool

@app.post("/api/readings", dependencies=[Depends(auth)])
def add_readings(items: List[Reading]):
    c = conn()
    c.executemany(
        "INSERT INTO readings(ts,temp,hum,gas,light,dist,status,obs) VALUES(?,?,?,?,?,?,?,?)",
        [(i.ts, i.temp, i.hum, i.gas, i.light, i.dist, i.status, i.obs) for i in items])
    c.commit(); c.close()
    return {"saved": len(items)}

@app.post("/api/eyes", dependencies=[Depends(auth)])
def add_eyes(items: List[Eye]):
    c = conn()
    c.executemany(
        "INSERT INTO eyes(ts,state,p_closed,perclos,drowsy) VALUES(?,?,?,?,?)",
        [(i.ts, i.state, i.p_closed, i.perclos, int(i.drowsy)) for i in items])
    c.commit(); c.close()
    return {"saved": len(items)}

@app.get("/api/readings", dependencies=[Depends(auth)])
def latest(limit: int = 20):
    c = conn(); c.row_factory = sqlite3.Row
    rows = c.execute("SELECT * FROM readings ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    c.close()
    return [dict(r) for r in rows]
```

ถ้ามีไฟล์ `env.db` เก่าจากเวอร์ชันก่อน (ไม่มีคอลัมน์ `obs`) ให้ลบทิ้งก่อนรัน

## 9. ค่าที่ต้องแก้ก่อนรัน

| ค่า | อยู่ใน | ใส่อะไร |
|---|---|---|
| `WIFI_SSID`, `WIFI_PASS` | ESP32 | Wi-Fi 2.4 GHz (ไม่มีรหัสผ่าน: `""`) |
| `MQTT_HOST` | ESP32 | IP ของ Pi (`hostname -I` บน Pi) |
| `MQTT_PASS` | ESP32 | รหัสผ่านผู้ใช้ `esp32` ที่ตั้งไว้ |
| `MQTT_PASS` | `monitor.py`, `eye_monitor.py`, `uploader.py` | รหัสผ่านผู้ใช้ `pi` ที่ตั้งไว้ |
| `MODEL_PATH`, `YOUR_USER` | `eye_monitor.py` | path ของไฟล์ `.onnx` บน Pi |
| `API_URL` | `uploader.py` | IP ของ laptop (`ipconfig` / `ip a`) |
| `API_KEY` | `uploader.py` และ `server.py` | ค่าเดียวกัน |

**ข้อกำหนดเครือข่าย:** ESP32, Pi และ laptop ต้องอยู่ **เครือข่ายเดียวกัน** และไม่ใช่เครือข่ายที่แยกอุปกรณ์ออกจากกัน (Wi-Fi แขก/มหาวิทยาลัย) ถ้าเจอปัญหา ใช้ hotspot มือถือที่ตั้งรหัสผ่าน และเปิดพอร์ต 8000 ใน firewall ของ laptop

## 10. ลำดับการรันและทดสอบ

**ขั้น 1: broker** (บน Pi สองหน้าต่าง)
```bash
mosquitto_sub -h localhost -u pi -P PI_PASSWORD -t 'esp32/#' -v
mosquitto_pub -h localhost -u pi -P PI_PASSWORD -t esp32/test -m hi
```
หน้าต่างแรกต้องเห็น `esp32/test hi`

**ขั้น 2: ESP32** อัปโหลดโค้ด เปิด Serial Monitor (115200) ต้องเห็น
```
WiFi ....... connected, IP: 192.168.1.77
MQTT -> 192.168.1.50 ... connected
{"temp":29.0,"hum":61.0,"gas":1820,"light":2410,"dist":87.3,"obs":0}
```
และหน้าต่าง `mosquitto_sub` ต้องเห็น `esp32/sensors` ทุก 2 วินาที

**ขั้น 3: ทดสอบอุปกรณ์ทีละชิ้น** (สั่งจาก Pi)
```bash
mosquitto_pub -u pi -P PI_PASSWORD -t esp32/cmd/led -m red      # LED บนบอร์ดเป็นสีแดง
mosquitto_pub -u pi -P PI_PASSWORD -t esp32/cmd/lock -m unlock  # servo ไป 90°
mosquitto_pub -u pi -P PI_PASSWORD -t esp32/cmd/lock -m lock    # servo กลับ 0°
```
ยื่นมือหน้า KY-032 → LED บนโมดูลติด และ `"obs":1`

**ขั้น 4: โมเดลตา** (ใช้รูปตาที่ตัดมา เปิดหนึ่งรูป ปิดหนึ่งรูป)
```bash
source ~/sensor-env/bin/activate
python3 eye_monitor.py --image open_eye.jpg      # p_closed ควรต่ำ (~0)
python3 eye_monitor.py --image closed_eye.jpg    # p_closed ควรสูง (~1)
```
ถ้าผลกลับด้าน สลับ `CLOSED_INDEX` (0↔1) หรือ `SINGLE_OUTPUT_IS_CLOSED` ถ้าผลมั่ว ตรวจ `SCALE`, `MEAN/STD`, `TRAIN_RGB`

**ขั้น 5: รันทั้งระบบ** (เปิดหลายเทอร์มินัล แต่ละอันบน Pi รัน `source ~/sensor-env/bin/activate` ก่อน)

| เทอร์มินัล | เครื่อง | คำสั่ง |
|---|---|---|
| 1 | Laptop | `uvicorn server:app --host 0.0.0.0 --port 8000` |
| 2 | Pi | `python3 monitor.py` |
| 3 | Pi | `python3 eye_monitor.py` |
| 4 | Pi | `python3 uploader.py` |

ESP32 ทำงานทันทีที่ได้รับไฟ ไม่ต้องรันอะไรเพิ่ม

**ขั้น 6: ทดสอบสถานการณ์จริง**

| ทำอะไร | ผลที่ควรเห็น |
|---|---|
| ลมหายใจอุ่นๆ ใส่ KY-015 | ความชื้นพุ่ง → WARNING → LED เหลือง |
| แอลกอฮอล์เช็ดมือเข้าใกล้ MQ135 (ห้ามแตะเซนเซอร์) | ค่า `gas` เพิ่ม → NOT OK → LED แดง + buzzer ร้อง + ถ่ายภาพ |
| บังแสง KY-018 | WARNING เรื่องแสง → LED เหลือง |
| มือเข้าใกล้ HY-SRF05 | ขึ้น "person present" |
| หลับตานิ่ง ~2 วินาทีหน้ากล้อง | `"drowsy": true` buzzer ร้องเสียงสูง |
| ยื่นมือหน้า KY-032 | `| OBSTACLE` ในบรรทัด print |
| ดูข้อมูลที่ laptop | เปิด `http://localhost:8000/docs` ลอง `GET /api/readings` (ใส่ header `X-API-Key`) |

**ขั้น 7: ทดสอบกรณี laptop ปิด** ปิด server รอ 30 วินาที (`uploader.py` ขึ้น `upload failed`) เปิดใหม่ ข้อมูลที่ค้างต้องถูกส่งตามมาครบ

## 11. Calibrate

1. **MQ135:** warm-up 3-5 นาทีในห้องอากาศสะอาด ดูค่า `gas` ใน Serial Monitor ใส่เป็น `GAS_BASE` ค่าที่ได้เป็นค่าดิบ ไม่ใช่ ppm ในรายงานให้เขียนว่าเป็นค่าสัมพัทธ์
2. **KY-018:** ดูค่าที่แสงปกติ แล้วบังมือ ดูว่าค่าขึ้นหรือลง จากนั้นตั้ง `DARK_BELOW` (ถ้ากลับด้านให้สลับเครื่องหมาย)
3. **KY-032:** ปรับตัวต้านทานปรับระยะจนไฟติดที่ระยะที่ต้องการ ใช้ได้ดีกับวัตถุสีอ่อนในที่ร่ม วัตถุสีดำและแสงแดดรบกวนผลได้
4. **อุณหภูมิ/ความชื้น:** เกณฑ์ใน `evaluate()` เป็นค่าตั้งต้นสำหรับงานออฟฟิศ ปรับตามที่โปรเจกต์กำหนด
5. **ตาเปิด/ปิด:** เปิดดูภาพ `debug_eye0.jpg` / `debug_eye1.jpg` ที่ถูกบันทึกครั้งแรก ต้องเห็นตาเต็มๆ ถ้าตัดเพี้ยนให้ปรับ `EYE_REGIONS`

## 12. แก้ปัญหา

| อาการ | สาเหตุ / วิธีแก้ |
|---|---|
| Mosquitto สตาร์ทไม่ขึ้น | `sudo journalctl -xeu mosquitto --no-pager \| tail -20` สาเหตุที่พบบ่อยคือสิทธิ์ไฟล์ passwd (`chown mosquitto:mosquitto`) หรือ `lab.conf` พิมพ์ผิด |
| ESP32 ขึ้น `FAILED rc=-2` | ต่อ broker ไม่ถึง: เช็ค IP ใน `MQTT_HOST`, broker ฟังบน `0.0.0.0:1883` (`sudo ss -ltnp \| grep 1883`), ทั้งสองเครื่องอยู่วงเดียวกัน (`ping`) ไม่ใช่ Wi-Fi ที่แยกอุปกรณ์ |
| ESP32 ขึ้น `rc=4` หรือ `5` | ชื่อผู้ใช้/รหัสผ่าน MQTT ผิด |
| `GPIO busy` / กล้องเปิดไม่ได้ | มีโปรเซสอื่นถืออยู่ ห้ามรันสคริปต์ซ้ำ และมีแค่ `eye_monitor.py` ที่ใช้กล้อง, มีแค่ `monitor.py` ที่ใช้ buzzer |
| `upload failed` | IP ของ laptop ผิด, server ไม่ได้รันด้วย `--host 0.0.0.0`, firewall ปิดพอร์ต 8000, หรือ `API_KEY` ไม่ตรงกัน |
| ESP32 รีเซ็ต / Wi-Fi หลุดตอน servo ขยับ | กระแสสูงเกิน: ใส่ตัวเก็บประจุ 100-470 µF คร่อม 5V-GND ใกล้ servo หรือใช้แหล่งจ่าย 5V แยก (ต่อ GND ร่วม) |
| Servo ไม่ขยับ | ตรวจสาย signal ที่ GPIO9 และสาย 5V, อัปเดต ESP32Servo เป็นเวอร์ชันล่าสุด |
| Servo ขยับเองตอน ESP32 เชื่อมต่อ | มีข้อความ `esp32/cmd/servo` ค้างใน broker ให้รันคำสั่งล้างในหัวข้อ 3 |
| `obs` ค้างเป็น 1 ตลอด | ปรับระยะตรวจจับของ KY-032 ให้สั้นลง ตรวจว่าจัมเปอร์ EN ยังอยู่ หรือกลับค่า `LOW`/`HIGH` |
| `obs` ไม่ขึ้นเป็น 1 | ตรวจไฟ 3V3 และสาย Out ที่ GPIO8 วัตถุสีดำและแสงแดดรบกวนได้ |
| MQ135 ที่ 3V3 ทำให้บอร์ดไม่เสถียร | heater กินกระแสราว 100 mA ถ้าเป็นปัญหา ให้ย้ายไปจ่าย 5V แล้วต่อ AO → 10kΩ → GPIO4 → 15kΩ → GND |
| `numpy` error ตอนรันบน Pi | `pip install "numpy<2"` |
| ผลตาเปิด/ปิดผิดทั้งหมด | ตรวจ preprocessing ให้ตรงกับตอนเทรน (ขั้น 4 ข้างบน) |
| เวลาในฐานข้อมูลเพี้ยน | Pi ไม่มีนาฬิกาที่ทำงานตอนปิดเครื่อง ถ้าไม่ได้ต่ออินเทอร์เน็ต เวลาอาจผิด ให้ใช้เวลา server ประทับแทน |

## 13. MQTT topics (อ้างอิง)

| Topic | ทิศทาง | ข้อมูล |
|---|---|---|
| `esp32/sensors` | ESP32 → Pi | JSON: temp, hum, gas, light, dist, obs |
| `esp32/status` | ESP32 → Pi | `online` / `offline` (retained) |
| `esp32/cmd/led` | Pi → ESP32 | `green` / `yellow` / `red` / `off` |
| `esp32/cmd/servo` | Pi → ESP32 | มุม 0-180 |
| `esp32/cmd/lock` | Pi → ESP32 | `lock` / `unlock` |
| `esp32/cmd/interval` | Pi → ESP32 | รอบส่งข้อมูล (ms) |
| `pi/status` | `monitor.py` → ทุกคน | JSON: status (OK/WARNING/NOT OK), issues (retained) |
| `pi/eyes` | `eye_monitor.py` → ทุกคน | JSON: state, p_closed, perclos, drowsy |

ถ้ายังติดตรงขั้นไหน ส่งข้อความ error หรือบรรทัดที่ขึ้นใน Serial Monitor / เทอร์มินัลมาให้ดูได้เลย และถ้าต้องการให้ล็อกฝาสัมพันธ์กับระบบ (เช่น ปลดล็อกได้เฉพาะเมื่อสถานะ OK หรือใช้ KY-032 ตรวจว่าฝาปิดสนิทก่อนล็อก) บอกได้เลยครับ