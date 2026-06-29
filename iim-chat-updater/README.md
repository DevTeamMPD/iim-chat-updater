# IIM Chat Auto-Updater

ดึงข้อมูลแชท IIM จาก JST ERP โดยอัตโนมัติ ผ่าน Chrome DevTools Protocol (CDP)

## Features
- Login JST อัตโนมัติผ่าน Brave/Chrome
- ดึงแชทแบบ incremental (ต่อจากรอบที่แล้ว ไม่ดึงซ้ำ)
- รองรับ 100,000+ sessions โดยทยอยดึงทีละ 20 นาที
- Export เป็น JSON + HTML Dashboard

## วิธีใช้

### 1. ติดตั้ง
```bash
pip install -r requirements.txt
```

### 2. ตั้งค่า credentials
```bash
copy .env.example .env
# แก้ไข .env ใส่ email/password ของคุณ
```

### 3. รัน
```bash
python iim_update.py
```
หรือดับเบิลคลิก `iim_update.bat`

## Output
- `IIM_Chats_YYYYMMDD.json` — ข้อมูลทุก session
- `IIM_Chats_Preview_YYYYMMDD.html` — HTML Dashboard

## หมายเหตุ
- ต้องเปิด Brave หรือ Chrome ไว้ก่อน (script จะจัดการ CDP port เอง)
- รันซ้ำได้เรื่อยๆ — จะดึงเฉพาะ session ที่เปลี่ยนแปลง
- ถ้ามีหลาย 100,000 sessions ให้รันหลายรอบ (20 นาที/รอบ) จะดึงครบเอง
