from plyer import notification
import os

PREF_FILE = os.path.join(os.path.dirname(__file__), "notif_pref.txt")

def set_notification_pref(enabled: bool):
    with open(PREF_FILE, "w") as f:
        f.write("1" if enabled else "0")

def get_notification_pref() -> bool:
    if not os.path.exists(PREF_FILE):
        return True
    with open(PREF_FILE, "r") as f:
        return f.read().strip() == "1"

def send_notification(message):
    if not get_notification_pref():
        return
    notification.notify(
        title="Data Center News Feed",
        message=message,
        timeout=10
    )