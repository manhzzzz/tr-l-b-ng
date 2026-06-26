"""
MQTT Handler
- Kết nối MQTT Broker (Mosquitto)
- Publish lệnh điều khiển tới ESP32
- Subscribe nhận phản hồi từ ESP32
"""

import json
import logging
import threading
import time
import paho.mqtt.client as mqtt
from config import (
    MQTT_BROKER, MQTT_PORT, MQTT_KEEPALIVE,
    TOPIC_COMMAND, TOPIC_FEEDBACK, TOPIC_DEVICE_STATUS,
    DEVICES
)

logger = logging.getLogger(__name__)


class MQTTHandler:
    """Quản lý giao tiếp MQTT giữa Python Server và ESP32."""
    
    def __init__(self, on_feedback_callback=None):
        """
        Args:
            on_feedback_callback: Hàm callback khi nhận phản hồi từ ESP32
                                  Signature: callback(feedback_dict)
        """
        self.client = mqtt.Client(client_id="python_server", protocol=mqtt.MQTTv311)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        
        self.on_feedback = on_feedback_callback
        self.connected = False
        
        # Synchronization cho wait_for_feedback
        self._feedback_event = threading.Event()
        self._last_feedback = None
        
        # Lưu trạng thái phần cứng để AI có ngữ cảnh
        self.device_states = {dev_id: "unknown" for dev_id in DEVICES.keys()}
        
    def connect(self) -> bool:
        """Kết nối tới MQTT Broker."""
        try:
            logger.info(f"[MQTT] Đang kết nối tới {MQTT_BROKER}:{MQTT_PORT}...")
            self.client.connect(MQTT_BROKER, MQTT_PORT, MQTT_KEEPALIVE)
            self.client.loop_start()
            
            # Chờ kết nối thành công (tối đa 5 giây)
            for _ in range(50):
                if self.connected:
                    return True
                time.sleep(0.1)
            
            logger.warning("[MQTT] Timeout khi kết nối!")
            return False
            
        except Exception as e:
            logger.error(f"[MQTT] Lỗi kết nối: {e}")
            return False
    
    def disconnect(self):
        """Ngắt kết nối MQTT."""
        self.client.loop_stop()
        self.client.disconnect()
        logger.info("[MQTT] Đã ngắt kết nối.")
    
    def send_command(self, command: dict) -> bool:
        """
        Gửi lệnh điều khiển tới ESP32 qua MQTT.
        
        Args:
            command: {"action": "turn_on", "device": "light"}
        
        Returns:
            bool: True nếu gửi thành công
        """
        if not self.connected:
            logger.error("[MQTT] Chưa kết nối! Không thể gửi lệnh.")
            return False
        
        try:
            payload = json.dumps(command, ensure_ascii=False)
            result = self.client.publish(TOPIC_COMMAND, payload, qos=1)
            
            if result.rc == mqtt.MQTT_ERR_SUCCESS:
                logger.info(f"[MQTT] → Đã gửi lệnh: {payload}")
                return True
            else:
                logger.error(f"[MQTT] Gửi lệnh thất bại, rc={result.rc}")
                return False
                
        except Exception as e:
            logger.error(f"[MQTT] Lỗi gửi lệnh: {e}")
            return False
    
    def wait_for_feedback(self, timeout: float = 5.0) -> dict | None:
        """
        Chờ phản hồi từ ESP32.
        
        Args:
            timeout: Thời gian chờ tối đa (giây)
        
        Returns:
            dict: Phản hồi từ ESP32, hoặc None nếu timeout
        """
        self._feedback_event.clear()
        self._last_feedback = None
        
        logger.info(f"[MQTT] Đang chờ phản hồi... (timeout={timeout}s)")
        received = self._feedback_event.wait(timeout=timeout)
        
        if received:
            logger.info(f"[MQTT] ← Nhận phản hồi: {self._last_feedback}")
            return self._last_feedback
        else:
            logger.warning("[MQTT] ⚠ Timeout - không nhận được phản hồi từ ESP32!")
            return None
    
    # ========================================
    # MQTT Callbacks
    # ========================================
    
    def _on_connect(self, client, userdata, flags, rc):
        """Callback khi kết nối MQTT thành công."""
        if rc == 0:
            self.connected = True
            logger.info("[MQTT] ✓ Kết nối MQTT Broker thành công!")
            
            # Subscribe các topic cần thiết
            client.subscribe(TOPIC_FEEDBACK, qos=1)
            client.subscribe(TOPIC_DEVICE_STATUS, qos=0)
            logger.info(f"[MQTT] Subscribed: {TOPIC_FEEDBACK}, {TOPIC_DEVICE_STATUS}")
        else:
            logger.error(f"[MQTT] Kết nối thất bại, rc={rc}")
    
    def _on_disconnect(self, client, userdata, rc):
        """Callback khi mất kết nối MQTT."""
        self.connected = False
        if rc != 0:
            logger.warning(f"[MQTT] Mất kết nối bất thường, rc={rc}. Đang thử kết nối lại...")
        else:
            logger.info("[MQTT] Đã ngắt kết nối.")
    
    def _on_message(self, client, userdata, msg):
        """Callback khi nhận message MQTT."""
        try:
            topic = msg.topic
            payload = json.loads(msg.payload.decode('utf-8'))
            
            if topic == TOPIC_FEEDBACK:
                logger.info(f"[MQTT] ← Message [{topic}]: {payload}")
                self._last_feedback = payload
                self._feedback_event.set()
                
                # Cập nhật state nếu ESP32 trả về
                if "device" in payload and "state" in payload:
                    self.device_states[payload["device"]] = payload["state"]
                    
                if self.on_feedback:
                    self.on_feedback(payload)
                    
            elif topic == TOPIC_DEVICE_STATUS:
                logger.debug(f"[MQTT] ← Message [{topic}]: {payload}")
                logger.debug(f"[MQTT] Device status: {payload}")
                
        except json.JSONDecodeError:
            logger.error(f"[MQTT] Lỗi parse JSON: {msg.payload}")
        except Exception as e:
            logger.error(f"[MQTT] Lỗi xử lý message: {e}")
            
    def get_device_states(self) -> dict:
        """Lấy toàn bộ trạng thái hiện tại của thiết bị."""
        return self.device_states


def test_mqtt_connection() -> bool:
    """Kiểm tra kết nối MQTT Broker."""
    handler = MQTTHandler()
    result = handler.connect()
    if result:
        handler.disconnect()
    return result
