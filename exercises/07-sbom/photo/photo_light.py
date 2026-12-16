"""演習4：暗い場所で撮った点検の写真を、明るくする処理です。

run.sh がアプリに足します。受講者ごとにアプリの中身が違っても、全員が同じ体験をできるように、
アプリのほかの処理とは分けてあります。
/photo-check を開くと、小さな見本の写真を1枚明るくしてみて、できたかどうかを返します。
ステージングへのデプロイのあとに、自動のテストがここを開きます。外からの入力は受け取りません。
"""
import io
import json
import traceback


def brighten(image):
    """写真を1.5倍の明るさにする"""
    from PIL import Image, ImageMath

    channels = [
        ImageMath.eval("convert(min(a * 3 / 2, 255), 'L')", a=channel)
        for channel in image.convert("RGB").split()
    ]
    return Image.merge("RGB", channels)


def check():
    """見本の写真（WebP）を作って明るくし、本当に明るくなったかを調べる"""
    from PIL import Image

    data = io.BytesIO()
    Image.new("RGB", (16, 16), (100, 100, 100)).save(data, "WEBP", lossless=True)
    data.seek(0)
    with Image.open(data) as photo:
        result = brighten(photo)
    # 直し方によって端数が変わっても通るように、少し幅を持たせる
    if result.size != (16, 16) or not all(140 <= v <= 160 for v in result.getpixel((0, 0))):
        raise ValueError("写真が明るくなっていません")


class PhotoCheck:
    """アプリの手前で /photo-check にだけ答える。ほかのURLは、そのままアプリに渡す"""

    def __init__(self, wsgi_app):
        self.wsgi_app = wsgi_app

    def __call__(self, environ, start_response):
        if environ.get("PATH_INFO") != "/photo-check":
            return self.wsgi_app(environ, start_response)
        try:
            check()
            status, body = "200 OK", {"photo": "ok"}
        except Exception as e:
            traceback.print_exc()
            status = "500 Internal Server Error"
            body = {"photo": "ng", "file": "app/photo_light.py", "error": f"{type(e).__name__}: {e}"}
        start_response(status, [("Content-Type", "application/json; charset=utf-8"), ("Cache-Control", "no-store")])
        return [json.dumps(body, ensure_ascii=False).encode("utf-8")]
