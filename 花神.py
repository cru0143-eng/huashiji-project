import os
import base64
import json
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware  # 新增跨域导入
import requests
from PIL import Image  # 图片自动预处理

# ===================== 请替换成你自己的密钥 =====================
API_KEY = "6TJXB2CNsBlmzXcClxOzhXYy"
SECRET_KEY = "Ca9Xp27x3kuqcFd8rnrozzu6NOAp9tqf"
# ==============================================================

UPLOAD_DIR = "uploads"
USER_DATA_FILE = "user_data.json"

Path(UPLOAD_DIR).mkdir(exist_ok=True)
app = FastAPI(title="花时纪 - 植物识别打卡模块")

# --- 核心：允许跨域访问（解决网页无法连接后端问题） ---
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 允许所有来源
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- 核心：图片自动预处理函数（解决手机拍照识别失败问题） ---
def preprocess_image(input_path: str) -> str:
    try:
        with Image.open(input_path) as img:
            # 1. 统一转成RGB模式（解决HEIC/PNG透明通道/特殊编码问题）
            if img.mode in ("RGBA", "P", "CMYK"):
                img = img.convert("RGB")
            # 2. 压缩尺寸（长边不超过1024px，避免超过百度接口4MB限制）
            max_dim = 1024
            if max(img.size) > max_dim:
                img.thumbnail((max_dim, max_dim))
            # 3. 临时保存为标准JPG
            temp_path = Path(input_path).parent / "temp_standard.jpg"
            img.save(temp_path, format="JPEG", quality=85, optimize=True)

        # 4. 转成base64
        with open(temp_path, "rb") as f:
            image_base64 = base64.b64encode(f.read()).decode("utf-8")

        # 5. 清理临时文件
        os.remove(temp_path)
        return image_base64
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"图片处理失败：{str(e)}")


# --- 获取百度AI临时通行证 ---
def get_access_token():
    url = "https://aip.baidubce.com/oauth/2.0/token"
    params = {
        "grant_type": "client_credentials",
        "client_id": API_KEY,
        "client_secret": SECRET_KEY
    }
    response = requests.post(url, params=params)
    if response.status_code == 200:
        return response.json().get("access_token")
    raise HTTPException(status_code=500, detail="获取百度AI授权失败，请检查密钥是否正确")


# --- 加载用户数据 ---
def load_user_data():
    if not os.path.exists(USER_DATA_FILE):
        return {}
    with open(USER_DATA_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


# --- 保存用户数据 ---
def save_user_data(data):
    with open(USER_DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# --- 上传花卉图片并识别接口 ---
@app.post("/api/upload_flower/{user_id}")
async def upload_flower(user_id: str, file: UploadFile = File(...)):
    # 1. 保存用户上传的原始图片
    file_path = os.path.join(UPLOAD_DIR, f"{user_id}_{file.filename}")
    with open(file_path, "wb") as f:
        f.write(await file.read())

    # 2. 自动预处理图片（手机拍照也能识别）
    image_base64 = preprocess_image(file_path)

    # 3. 调用百度植物识别接口
    access_token = get_access_token()
    url = "https://aip.baidubce.com/rest/2.0/image-classify/v1/plant"
    params = {"access_token": access_token}
    data = {"image": image_base64}
    headers = {"Content-Type": "application/x-www-form-urlencoded"}

    response = requests.post(url, params=params, data=data, headers=headers)
    result = response.json()

    # 处理识别错误
    if "error_code" in result:
        raise HTTPException(status_code=400, detail=f"识别失败：{result.get('error_msg', '未知错误')}")
    if not result.get("result"):
        raise HTTPException(status_code=400, detail="未识别到植物，请换一张清晰的花卉图片重试")

    # 4. 更新用户积分和打卡天数
    user_data = load_user_data()
    if user_id not in user_data:
        user_data[user_id] = {"nutrient": 0, "checkin_days": 0}
    user_data[user_id]["nutrient"] += 10
    user_data[user_id]["checkin_days"] += 1
    save_user_data(user_data)

    # 5. 返回识别结果
    return JSONResponse({
        "status": "success",
        "user_id": user_id,
        "flower_name": result["result"][0]["name"],
        "confidence": f"{result['result'][0]['score']:.4f}",
        "current_nutrient": user_data[user_id]["nutrient"],
        "total_checkin_days": user_data[user_id]["checkin_days"],
        "message": f"成功识别到【{result['result'][0]['name']}】，获得10养料！"
    })

""" 
if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)"""