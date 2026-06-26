/*
  ESP32 IoT Node - Smart Home Controller (Arduino C++)
  - Kết nối WiFi tự động
  - Kết nối MQTT Broker (Mosquitto)
  - Đăng ký nhận lệnh từ topic "home/command"
  - Phân tích cú pháp JSON bằng thư viện ArduinoJson
  - Điều khiển các chân GPIO (LED, Relay active-high/active-low)
  - Gửi phản hồi (feedback) về topic "home/feedback" và trạng thái online về "home/status"

  YÊU CẦU THƯ VIỆN (Cài đặt qua Arduino IDE Library Manager):
  1. PubSubClient (bởi Nick O'Leary)
  2. ArduinoJson (bởi Benoit Blanchon)
*/

#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <ESP32Servo.h>

// ============================================================
// CẤU HÌNH HỆ THỐNG - SỬA CHO PHÙ HỢP
// ============================================================
const char* ssid = "PTIT.HCM_SV";           // Tên WiFi nhà bạn
const char* password = "";   // Mật khẩu WiFi

const char* mqtt_server = "10.251.6.229";     // IP máy tính chạy Mosquitto Broker
const int mqtt_port = 1883;                    // Port mặc định MQTT
const char* client_id = "esp32_iot_node";      // Client ID của ESP32

// MQTT Topics
const char* topic_command = "home/command";    // Topic nhận lệnh từ Python Server
const char* topic_feedback = "home/feedback";  // Topic gửi phản hồi kết quả
const char* topic_status = "home/status";      // Topic báo cáo trạng thái Online/Offline

// Cấu trúc khai báo thiết bị
struct Device {
  const char* id;          // ID thiết bị (light, fan, ac...)
  int pin;                 // Chân GPIO trên ESP32
  bool active_low;         // True nếu dùng Relay Active-Low, False nếu Active-High
  const char* description; // Mô tả tiếng Việt không dấu
  bool blinking;           // Trạng thái đang nhấp nháy
  unsigned long last_blink_time; // Thời điểm nhấp nháy cuối
  bool blink_state;        // Trạng thái bật/tắt hiện tại khi nháy
};

// GPIO Mapping (Trùng khớp với thiết lập của Python Server)
Device devices[] = {
  {"light",  4,  false, "Den LED", false, 0, false},          // GPIO4 - Light LED
  {"servo",  18, false, "Cua Servo", false, 0, false},        // GPIO18 - Servo Door
  {"oled",   21, false, "OLED Tivi", false, 0, false}         // I2C SDA=21, SCL=22 - TV Screen
};
const int num_devices = sizeof(devices) / sizeof(Device);



WiFiClient espClient;
PubSubClient client(espClient);
unsigned long last_status_time = 0;

// Cấu hình OLED
#define SCREEN_WIDTH 128
#define SCREEN_HEIGHT 64
#define OLED_RESET    -1
Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, OLED_RESET);
bool oled_on = false;
int tv_channel = 1; // Kenh hien tai (1 = Ronaldo, 2 = Messi)

// Cấu hình Servo
Servo myServo;
const int SERVO_PIN = 18;
bool servo_open = false;

// ============================================================
// ============================================================
// HÀM VẼ GIAO DIỆN OLED CHI TIẾT
// ============================================================
void draw_oled_ronaldo() {
  display.clearDisplay();
  
  // Vẽ viền TV
  display.drawRect(0, 0, 128, 64, SSD1306_WHITE);
  
  // Tiêu đề kênh
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);
  display.setCursor(8, 6);
  display.print("KENH 1: CR7 TV");
  display.drawLine(5, 15, 123, 15, SSD1306_WHITE);
  
  // Vẽ áo thi đấu (Jersey) của Ronaldo ở bên trái (x=20, y=22)
  // Thân áo
  display.drawRect(20, 22, 24, 32, SSD1306_WHITE);
  // Tay áo trái
  display.drawLine(20, 22, 12, 30, SSD1306_WHITE);
  display.drawLine(12, 30, 20, 34, SSD1306_WHITE);
  // Tay áo phải
  display.drawLine(44, 22, 52, 30, SSD1306_WHITE);
  display.drawLine(52, 30, 44, 34, SSD1306_WHITE);
  // Số 7
  display.setCursor(29, 34);
  display.setTextSize(1);
  display.print("7");
  
  // Vẽ quả bóng ở bên phải (x=90, y=36, bán kính=8)
  display.drawCircle(90, 36, 8, SSD1306_WHITE);
  display.drawCircle(90, 36, 4, SSD1306_WHITE); // Nhân bóng
  display.drawLine(90, 28, 90, 44, SSD1306_WHITE);
  display.drawLine(82, 36, 98, 36, SSD1306_WHITE);
  
  // Text chữ SIUUUU
  display.setCursor(75, 20);
  display.setTextSize(1);
  display.print("SIUUUU!");
  
  display.display();
}

void draw_oled_messi() {
  display.clearDisplay();
  
  // Vẽ viền TV
  display.drawRect(0, 0, 128, 64, SSD1306_WHITE);
  
  // Tiêu đề kênh
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);
  display.setCursor(8, 6);
  display.print("KENH 2: M10 TV");
  display.drawLine(5, 15, 123, 15, SSD1306_WHITE);
  
  // Vẽ áo thi đấu (Jersey) của Messi ở bên trái (x=20, y=22)
  // Thân áo
  display.drawRect(20, 22, 24, 32, SSD1306_WHITE);
  // Tay áo trái
  display.drawLine(20, 22, 12, 30, SSD1306_WHITE);
  display.drawLine(12, 30, 20, 34, SSD1306_WHITE);
  // Tay áo phải
  display.drawLine(44, 22, 52, 30, SSD1306_WHITE);
  display.drawLine(52, 30, 44, 34, SSD1306_WHITE);
  // Số 10
  display.setCursor(26, 34);
  display.setTextSize(1);
  display.print("10");
  
  // Vẽ quả bóng ở bên phải (x=90, y=36, bán kính=8)
  display.drawCircle(90, 36, 8, SSD1306_WHITE);
  display.drawCircle(90, 36, 4, SSD1306_WHITE); // Nhân bóng
  display.drawLine(90, 28, 90, 44, SSD1306_WHITE);
  display.drawLine(82, 36, 98, 36, SSD1306_WHITE);
  
  // Text chữ GOAT & Vương miện nhỏ
  display.setCursor(75, 20);
  display.setTextSize(1);
  display.print("G.O.A.T");
  
  // Vương miện (Crown) đơn giản phía trên chữ GOAT
  display.drawLine(75, 14, 95, 14, SSD1306_WHITE);
  display.drawLine(75, 14, 75, 8, SSD1306_WHITE);
  display.drawLine(75, 8, 85, 14, SSD1306_WHITE);
  display.drawLine(85, 14, 85, 8, SSD1306_WHITE);
  display.drawLine(85, 8, 95, 14, SSD1306_WHITE);
  display.drawLine(95, 14, 95, 8, SSD1306_WHITE);
  
  display.display();
}

void draw_oled_tv_on() {
  if (tv_channel == 1) {
    draw_oled_ronaldo();
  } else {
    draw_oled_messi();
  }
}

void draw_oled_tv_off() {
  display.clearDisplay();
  
  // Hiển thị màn hình tắt
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);
  display.setCursor(20, 28);
  display.print("Tivi Dang Tat...");
  display.display();
  
  delay(1000);
  display.clearDisplay();
  display.display();
}

// ============================================================
// HÀM TIỆN ÍCH CHO THIẾT BỊ
// ============================================================

// Khởi tạo các chân GPIO và thư viện ngoại vi
void init_devices() {
  Serial.println("\n[INIT] Khoi tao thiet bi:");
  
  // Đèn light
  pinMode(4, OUTPUT);
  digitalWrite(4, LOW); // Đèn tắt ban đầu

  // Khởi tạo Servo
  myServo.attach(SERVO_PIN);
  myServo.write(0); // Đóng cửa ban đầu
  servo_open = false;

  // Khởi tạo OLED
  Wire.begin(21, 22);
  if(!display.begin(SSD1306_SWITCHCAPVCC, 0x3C)) {
    Serial.println(F("[OLED] SSD1306 allocation failed"));
  } else {
    display.clearDisplay();
    display.display();
    Serial.println(F("[OLED] Khoi tao OLED thanh cong"));
  }
  oled_on = false;
  
  Serial.println("  - ID: light | GPIO 4 | Init State: OFF (Den LED)");
  Serial.println("  - ID: servo | GPIO 18 | Init State: OFF (Cua Servo)");
  Serial.println("  - ID: oled | I2C SDA 21 | Init State: OFF (OLED Tivi)");
}

// Bật thiết bị
bool device_on(const char* device_id) {
  if (strcmp(device_id, "servo") == 0) {
    myServo.write(90); // Mở cửa 90 độ
    servo_open = true;
    return true;
  }
  if (strcmp(device_id, "oled") == 0) {
    draw_oled_tv_on();
    oled_on = true;
    return true;
  }
  for (int i = 0; i < num_devices; i++) {
    if (strcmp(devices[i].id, device_id) == 0) {
      if (devices[i].active_low) {
        digitalWrite(devices[i].pin, LOW);  // Active-low: LOW = ON
      } else {
        digitalWrite(devices[i].pin, HIGH); // Active-high: HIGH = ON
      }
      return true;
    }
  }
  return false;
}

// Tắt thiết bị
bool device_off(const char* device_id) {
  if (strcmp(device_id, "servo") == 0) {
    myServo.write(0); // Đóng cửa 0 độ
    servo_open = false;
    return true;
  }
  if (strcmp(device_id, "oled") == 0) {
    draw_oled_tv_off();
    oled_on = false;
    return true;
  }
  for (int i = 0; i < num_devices; i++) {
    if (strcmp(devices[i].id, device_id) == 0) {
      if (devices[i].active_low) {
        digitalWrite(devices[i].pin, HIGH); // Active-low: HIGH = OFF
      } else {
        digitalWrite(devices[i].pin, LOW);  // Active-high: LOW = OFF
      }
      return true;
    }
  }
  return false;
}

// Lấy trạng thái hiện tại (on/off)
const char* get_device_state(const char* device_id) {
  if (strcmp(device_id, "servo") == 0) {
    return servo_open ? "on" : "off";
  }
  if (strcmp(device_id, "oled") == 0) {
    return oled_on ? "on" : "off";
  }
  for (int i = 0; i < num_devices; i++) {
    if (strcmp(devices[i].id, device_id) == 0) {
      if (devices[i].blinking) {
        return "on";
      }
      int pin_val = digitalRead(devices[i].pin);
      if (devices[i].active_low) {
        return (pin_val == LOW) ? "on" : "off";
      } else {
        return (pin_val == HIGH) ? "on" : "off";
      }
    }
  }
  return "unknown";
}

void set_device_blinking(const char* device_id, bool blinking) {
  for (int i = 0; i < num_devices; i++) {
    if (strcmp(devices[i].id, device_id) == 0) {
      devices[i].blinking = blinking;
      if (blinking) {
        devices[i].last_blink_time = millis();
        devices[i].blink_state = true;
        device_on(device_id);
      }
      break;
    }
  }
}

void handle_blinking() {
  unsigned long current_time = millis();
  for (int i = 0; i < num_devices; i++) {
    if (devices[i].blinking) {
      if (current_time - devices[i].last_blink_time >= 500) { // Chớp tắt mỗi 500ms
        devices[i].last_blink_time = current_time;
        devices[i].blink_state = !devices[i].blink_state;
        if (devices[i].blink_state) {
          device_on(devices[i].id);
        } else {
          device_off(devices[i].id);
        }
      }
    }
  }
}

// ============================================================
// KẾT NỐI MẠNG & MQTT
// ============================================================

void setup_wifi() {
  delay(10);
  Serial.println();
  Serial.printf("[WiFi] Dang ket noi toi SSID: %s\n", ssid);

  WiFi.begin(ssid, password);

  int timeout = 0;
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
    timeout++;
    if (timeout > 30) { // Timeout sau 15s
      Serial.println("\n[WiFi] Khong the ket noi WiFi. Se tu dong thu lai...");
      return;
    }
  }

  Serial.println("\n[WiFi] ✓ Ket noi thanh cong!");
  Serial.print("[WiFi] Dia chi IP: ");
  Serial.println(WiFi.localIP());
}

// Báo cáo trạng thái ONLINE & danh sách thiết bị
void send_status() {
  StaticJsonDocument<256> doc;
  doc["status"] = "ONLINE";
  
  JsonArray devs = doc.createNestedArray("devices");
  for (int i = 0; i < num_devices; i++) {
    devs.add(devices[i].id);
  }
  doc["timestamp"] = millis() / 1000;

  char buffer[256];
  serializeJson(doc, buffer);
  client.publish(topic_status, buffer);
  Serial.printf("[MQTT] → Status: %s\n", buffer);
}

// Gửi phản hồi thực thi lệnh (feedback)
void send_feedback(const char* status, const char* device_id, const char* extra_key = nullptr, const char* extra_val = nullptr) {
  StaticJsonDocument<256> doc;
  doc["status"] = status;
  doc["device"] = device_id;
  doc["state"] = get_device_state(device_id);
  doc["timestamp"] = millis() / 1000;
  
  if (extra_key && extra_val) {
    doc[extra_key] = extra_val;
  }

  char buffer[256];
  serializeJson(doc, buffer);
  client.publish(topic_feedback, buffer);
  Serial.printf("[MQTT] → Feedback: %s\n", buffer);
}

// Nhận lệnh từ MQTT Broker
void callback(char* topic, byte* payload, unsigned int length) {
  Serial.print("\n[MQTT] ← Nhan command: ");
  String message = "";
  for (int i = 0; i < length; i++) {
    message += (char)payload[i];
  }
  Serial.println(message);



  StaticJsonDocument<256> doc;
  DeserializationError error = deserializeJson(doc, payload, length);
  
  if (error) {
    Serial.printf("[ERR] Parse JSON error: %s\n", error.c_str());
    send_feedback("ERROR", "", "msg", "JSON parse error");
    return;
  }

  const char* action = doc["action"];
  const char* device_id = doc["device"];

  if (!action || !device_id) {
    Serial.println("[ERR] Du lieu thieu 'action' hoac 'device'!");
    send_feedback("ERROR", "", "msg", "Missing action or device field");
    return;
  }

  Serial.printf("[CMD] Executing action '%s' for device '%s'\n", action, device_id);

  // Kiểm tra thiết bị có tồn tại trong danh sách không
  bool is_valid_device = false;
  for (int i = 0; i < num_devices; i++) {
    if (strcmp(devices[i].id, device_id) == 0) {
      is_valid_device = true;
      break;
    }
  }

  if (!is_valid_device) {
    Serial.printf("[ERR] Thiet bi '%s' khong ton tai!\n", device_id);
    send_feedback("ERROR", device_id, "msg", "Device not found");
    return;
  }

  // Thực thi action
  if (strcmp(action, "turn_on") == 0) {
    set_device_blinking(device_id, false);
    device_on(device_id);
    Serial.printf("[OK] Da BAT: %s\n", device_id);
    send_feedback("OK", device_id);
  }
  else if (strcmp(action, "turn_off") == 0) {
    set_device_blinking(device_id, false);
    device_off(device_id);
    Serial.printf("[OK] Da TAT: %s\n", device_id);
    send_feedback("OK", device_id);
  }
  else if (strcmp(action, "status") == 0) {
    const char* state = get_device_state(device_id);
    Serial.printf("[OK] Trang thai %s la: %s\n", device_id, state);
    send_feedback("OK", device_id);
  }
  else if (strcmp(action, "toggle") == 0) {
    set_device_blinking(device_id, false);
    const char* state = get_device_state(device_id);
    if (strcmp(state, "on") == 0) {
      device_off(device_id);
    } else {
      device_on(device_id);
    }
    Serial.printf("[OK] Da TOGGLE: %s (Trang thai moi: %s)\n", device_id, get_device_state(device_id));
    send_feedback("OK", device_id);
  }
  else if (strcmp(action, "blink") == 0) {
    set_device_blinking(device_id, true);
    Serial.printf("[OK] Da NHAP NHAY: %s\n", device_id);
    send_feedback("OK", device_id);
  }
  else if (strcmp(action, "change_channel") == 0) {
    if (strcmp(device_id, "oled") == 0) {
      if (!oled_on) {
        oled_on = true;
      }
      tv_channel = (tv_channel == 1) ? 2 : 1;
      draw_oled_tv_on();
      Serial.printf("[OK] Da chuyen sang Kenh %d: %s\n", tv_channel, (tv_channel == 1) ? "Ronaldo" : "Messi");
      send_feedback("OK", device_id, "channel", (tv_channel == 1) ? "Ronaldo" : "Messi");
    } else {
      Serial.printf("[ERR] Thiet bi '%s' khong ho tro chuyen kenh!\n", device_id);
      send_feedback("ERROR", device_id, "msg", "Device does not support change_channel");
    }
  }
  else {
    Serial.printf("[ERR] Action '%s' khong ho tro!\n", action);
    send_feedback("ERROR", device_id, "msg", "Unknown action");
  }


}

void reconnect() {
  // Loop cho đến khi kết nối lại thành công
  while (!client.connected()) {
    Serial.print("[MQTT] Dang ket noi lai Broker...");
    if (client.connect(client_id)) {
      Serial.println("✓ Thanh cong!");
      // Đăng ký lại topic command
      client.subscribe(topic_command, 1);
      Serial.printf("[MQTT] Subscribed to: %s\n", topic_command);
      // Gửi bản tin online
      send_status();
    } else {
      Serial.print("✗ That bai, rc=");
      Serial.print(client.state());
      Serial.println(". Se thu lai sau 5 giay...");
      // Đợi 5 giây trước khi kết nối lại
      delay(5000);
    }
  }
}

// ============================================================
// ARDUINO ENTRY POINTS
// ============================================================

void setup() {
  Serial.begin(115200);
  
  // Khởi tạo các pin đầu ra
  init_devices();



  // Cài đặt WiFi
  setup_wifi();

  // Cấu hình MQTT
  client.setServer(mqtt_server, mqtt_port);
  client.setCallback(callback);
}

void loop() {
  // Kiểm tra kết nối WiFi
  if (WiFi.status() != WL_CONNECTED) {
    setup_wifi();
  }

  // Kiểm tra kết nối MQTT
  if (!client.connected()) {
    reconnect();
  }
  
  client.loop();
  handle_blinking();

  // Báo cáo trạng thái online định kỳ mỗi 60 giây (keep alive/status update)
  unsigned long now = millis();
  if (now - last_status_time > 60000) {
    last_status_time = now;
    send_status();
  }
  
  delay(50); // Tránh loop quá nhanh làm nóng CPU
}
