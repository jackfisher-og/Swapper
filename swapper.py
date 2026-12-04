import sys
import os
import base64
import winreg
from io import BytesIO
from PIL import Image

SUPPORTED_FORMATS = {
    ".png": "PNG",
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".webp": "WEBP",
    ".bmp": "BMP",
    ".gif": "GIF",
    ".ico": "ICO"
}

MENU_FORMATS = ["PNG", "JPG", "WEBP", "BMP", "GIF", "ICO", "SVG"]

def get_executable_command(fmt):
    """Returns the exact command Windows should run when a menu item is clicked."""
    if getattr(sys, "frozen", False):
        # Running as a compiled PyInstaller .exe
        exe_path = sys.executable
        return f'"{exe_path}" "%1" "{fmt.lower()}"'
    else:
        # Running as a standard .py script
        python_exe = sys.executable.replace("python.exe", "pythonw.exe")
        if not os.path.exists(python_exe):
            python_exe = sys.executable
        script_path = os.path.abspath(__file__)
        return f'"{python_exe}" "{script_path}" "%1" "{fmt.lower()}"'

def get_log_path():
    """Saves error logs in the user's AppData folder (Program Files is read-only)."""
    app_data = os.getenv("LOCALAPPDATA") or os.path.expanduser("~")
    log_dir = os.path.join(app_data, "QuickImageConverter")
    os.makedirs(log_dir, exist_ok=True)
    return os.path.join(log_dir, "convert_error.log")

def convert_to_svg(img, output_path):
    """Wraps the raster image cleanly inside a valid SVG file."""
    width, height = img.size
    buffered = BytesIO()
    img.save(buffered, format="PNG")
    img_base64 = base64.b64encode(buffered.getvalue()).decode("utf-8")
    
    svg_content = f'''<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" 
     width="{width}" height="{height}" viewBox="0 0 {width} {height}">
  <image width="{width}" height="{height}" xlink:href="data:image/png;base64,{img_base64}" />
</svg>'''

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(svg_content)

def convert_image(file_path, target_ext):
    """Converts the image safely without corrupting transparency or color modes."""
    target_ext = target_ext.lower()
    if not target_ext.startswith("."):
        target_ext = "." + target_ext

    base_name, current_ext = os.path.splitext(file_path)
    if current_ext.lower() == target_ext:
        return

    output_path = f"{base_name}{target_ext}"
    counter = 1
    while os.path.exists(output_path):
        output_path = f"{base_name}_{counter}{target_ext}"
        counter += 1

    try:
        with Image.open(file_path) as img:
            if target_ext == ".svg":
                convert_to_svg(img, output_path)
                return

            if target_ext in [".jpg", ".jpeg", ".bmp"] and img.mode in ("RGBA", "LA", "P"):
                background = Image.new("RGB", img.size, (255, 255, 255))
                if img.mode == "P":
                    img = img.convert("RGBA")
                background.paste(img, mask=img.split()[-1])
                img = background
            elif target_ext not in [".png", ".webp", ".gif", ".ico"] and img.mode != "RGB":
                img = img.convert("RGB")

            pil_format = SUPPORTED_FORMATS.get(target_ext, "PNG")
            img.save(output_path, format=pil_format)
            
    except Exception as e:
        with open(get_log_path(), "a", encoding="utf-8") as f:
            f.write(f"Failed to convert {file_path} to {target_ext}: {e}\n")

def manage_registry(action="add"):
    """Adds or removes the cascading right-click menu in HKEY_CURRENT_USER."""
    for ext in SUPPORTED_FORMATS.keys():
        base_key_path = rf"Software\Classes\SystemFileAssociations\{ext}\shell\PyImageConvert"
        
        if action == "add":
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base_key_path) as key:
                winreg.SetValueEx(key, "MUIVerb", 0, winreg.REG_SZ, "Convert...")
                winreg.SetValueEx(key, "SubCommands", 0, winreg.REG_SZ, "")
            
            for fmt in MENU_FORMATS:
                if ext.lstrip(".").upper() == fmt or (ext == ".jpeg" and fmt == "JPG"):
                    continue
                
                sub_key_path = rf"{base_key_path}\shell\To_{fmt}"
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, sub_key_path) as sub_key:
                    winreg.SetValueEx(sub_key, "", 0, winreg.REG_SZ, f"To {fmt}")
                
                cmd_key_path = rf"{sub_key_path}\command"
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, cmd_key_path) as cmd_key:
                    winreg.SetValueEx(cmd_key, "", 0, winreg.REG_SZ, get_executable_command(fmt))

        elif action == "remove":
            try:
                for fmt in MENU_FORMATS:
                    sub_key_path = rf"{base_key_path}\shell\To_{fmt}"
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{sub_key_path}\command")
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub_key_path)
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{base_key_path}\shell")
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, base_key_path)
            except FileNotFoundError:
                pass

if __name__ == "__main__":
    if len(sys.argv) == 2:
        flag = sys.argv[1].lower()
        if flag == "--install":
            manage_registry("add")
        elif flag == "--uninstall":
            manage_registry("remove")
    elif len(sys.argv) == 3:
        convert_image(sys.argv[1], sys.argv[2])