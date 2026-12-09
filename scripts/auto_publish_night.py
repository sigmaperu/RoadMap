import copy
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

REPORTS_DIR = "reports"
PAYLOAD_PATH = os.path.join(REPORTS_DIR, "unidades_discord_payload.json")
LOCK_PATH = os.path.join("config", "portal_lock.json")
LIMA_TZ = timezone(timedelta(hours=-5))
DEFAULT_LOCK_MSG = "Programación en validación operativa. Tus rutas estarán disponibles próximamente."


def build_multipart(payload_obj, file_paths):
    boundary = f"----RoadMapDiscord{int(time.time() * 1000)}"
    chunks = []

    # 1) payload_json
    chunks.append(f"--{boundary}\r\n".encode("utf-8"))
    chunks.append(b'Content-Disposition: form-data; name="payload_json"\r\n')
    chunks.append(b"Content-Type: application/json; charset=utf-8\r\n\r\n")
    chunks.append(json.dumps(payload_obj, ensure_ascii=False).encode("utf-8"))
    chunks.append(b"\r\n")

    # 2) Archivos PNG adjuntos (files[0]..files[n])
    for idx, fpath in enumerate(file_paths):
        fname = os.path.basename(fpath)
        with open(fpath, "rb") as f:
            raw = f.read()
        chunks.append(f"--{boundary}\r\n".encode("utf-8"))
        chunks.append(
            f'Content-Disposition: form-data; name="files[{idx}]"; filename="{fname}"\r\n'.encode("utf-8")
        )
        chunks.append(b"Content-Type: image/png\r\n\r\n")
        chunks.append(raw)
        chunks.append(b"\r\n")

    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return boundary, b"".join(chunks)


def send_images_to_discord():
    webhook_url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if not webhook_url:
        raise RuntimeError("Falta el secret DISCORD_WEBHOOK_URL en sigmaperu/RoadMap.")

    with open(PAYLOAD_PATH, "r", encoding="utf-8") as f:
        payload = copy.deepcopy(json.load(f))

    file_paths = []
    for embed in payload.get("embeds", []):
        img_url = embed.get("image", {}).get("url", "")
        fname = img_url.split("?")[0].rsplit("/", 1)[-1]
        fpath = os.path.join(REPORTS_DIR, fname)
        if not os.path.exists(fpath):
            raise RuntimeError(f"No se encontró la imagen generada: {fpath}")
        embed["image"]["url"] = f"attachment://{fname}"
        file_paths.append(fpath)

    boundary, body = build_multipart(payload, file_paths)
    req = urllib.request.Request(
        webhook_url,
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "RoadMapBot/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            if resp.status not in (200, 204):
                raise RuntimeError(f"Discord devolvió estado inesperado: HTTP {resp.status}")
            print(f"OK: {len(file_paths)} imágenes enviadas a Discord (HTTP {resp.status}).")
    except urllib.error.HTTPError as exc:
        err_txt = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"Error enviando a Discord (HTTP {exc.code}): {err_txt}")


def lock_portal():
    os.makedirs(os.path.dirname(LOCK_PATH), exist_ok=True)
    now_str = datetime.now(LIMA_TZ).strftime("%d/%m/%Y %H:%M")

    cfg = {"bloqueado": True, "mensaje": DEFAULT_LOCK_MSG, "actualizado": now_str}
    if os.path.exists(LOCK_PATH):
        try:
            with open(LOCK_PATH, "r", encoding="utf-8") as f:
                existing = json.load(f)
            if isinstance(existing, dict) and existing.get("mensaje"):
                cfg["mensaje"] = existing["mensaje"]
        except Exception:
            pass

    cfg["bloqueado"] = True
    cfg["actualizado"] = now_str

    with open(LOCK_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    print(f"OK: Portal bloqueado automáticamente ({now_str}).")


def main():
    send_images_to_discord()
    # Solo llega aquí si Discord confirmó el envío sin errores
    lock_portal()


if __name__ == "__main__":
    main()
