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

def get_executable_command(action_arg):
    if getattr(sys, "frozen", False):
        exe_path = sys.executable
        return f'"{exe_path}" "%1" "{action_arg.lower()}"'
    else:
        python_exe = sys.executable.replace("python.exe", "pythonw.exe")
        if not os.path.exists(python_exe):
            python_exe = sys.executable
        script_path = os.path.abspath(__file__)
        return f'"{python_exe}" "{script_path}" "%1" "{action_arg.lower()}"'

def get_log_path():
    app_data = os.getenv("LOCALAPPDATA") or os.path.expanduser("~")
    log_dir = os.path.join(app_data, "QuickImageConverter")
    os.makedirs(log_dir, exist_ok=True)
    return os.path.join(log_dir, "convert_error.log")

def convert_to_svg(img, output_path):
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

def optimize_image(file_path):
    base_name, current_ext = os.path.splitext(file_path)
    ext_lower = current_ext.lower()
    
    if ext_lower not in SUPPORTED_FORMATS:
        return

    # Create a temporary file path so we don't overwrite the original until compression succeeds
    temp_path = f"{base_name}_opt_temp{current_ext}"
    counter = 1
    while os.path.exists(temp_path):
        temp_path = f"{base_name}_opt_temp_{counter}{current_ext}"
        counter += 1

    try:
        with Image.open(file_path) as img:
            pil_format = SUPPORTED_FORMATS[ext_lower]
            
            # Apply smart compression based on the image format
            if pil_format in ["JPEG", "WEBP"]:
                # Visually lossless compression + data packing
                img.save(temp_path, format=pil_format, optimize=True, quality=85)
            elif pil_format == "PNG":
                # 100% mathematically lossless packing
                img.save(temp_path, format=pil_format, optimize=True)
            else:
                # Re-saving strips heavy invisible metadata
                img.save(temp_path, format=pil_format)

        # Replace the original file with the compressed copy
        os.replace(temp_path, file_path)

    except Exception as e:
        # If anything goes wrong, clean up the temp file and keep the original safe
        if os.path.exists(temp_path):
            os.remove(temp_path)
        with open(get_log_path(), "a", encoding="utf-8") as f:
            f.write(f"Failed to optimize {file_path}: {e}\n")

def manage_registry(action="add"):
    for ext in SUPPORTED_FORMATS.keys():
        convert_key_path = rf"Software\Classes\SystemFileAssociations\{ext}\shell\PyImageConvert"
        optimize_key_path = rf"Software\Classes\SystemFileAssociations\{ext}\shell\PyImageOptimize"
        
        if action == "add":
            # 1. Add "Convert..." menu
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, convert_key_path) as key:
                winreg.SetValueEx(key, "MUIVerb", 0, winreg.REG_SZ, "Convert...")
                winreg.SetValueEx(key, "SubCommands", 0, winreg.REG_SZ, "")
            
            for fmt in MENU_FORMATS:
                if ext.lstrip(".").upper() == fmt or (ext == ".jpeg" and fmt == "JPG"):
                    continue
                
                sub_key_path = rf"{convert_key_path}\shell\To_{fmt}"
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, sub_key_path) as sub_key:
                    winreg.SetValueEx(sub_key, "", 0, winreg.REG_SZ, f"To {fmt}")
                
                cmd_key_path = rf"{sub_key_path}\command"
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, cmd_key_path) as cmd_key:
                    winreg.SetValueEx(cmd_key, "", 0, winreg.REG_SZ, get_executable_command(fmt))

            # 2. Add standalone "Optimize" button
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, optimize_key_path) as opt_key:
                winreg.SetValueEx(opt_key, "", 0, winreg.REG_SZ, "Optimize")
            
            opt_cmd_path = rf"{optimize_key_path}\command"
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, opt_cmd_path) as opt_cmd_key:
                winreg.SetValueEx(opt_cmd_key, "", 0, winreg.REG_SZ, get_executable_command("optimize"))

        elif action == "remove":
            # Remove "Convert..." menu
            try:
                for fmt in MENU_FORMATS:
                    sub_key_path = rf"{convert_key_path}\shell\To_{fmt}"
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{sub_key_path}\command")
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub_key_path)
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{convert_key_path}\shell")
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, convert_key_path)
            except FileNotFoundError:
                pass

            # Remove "Optimize" button
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{optimize_key_path}\command")
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, optimize_key_path)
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
        action = sys.argv[2].lower()
        if action == "optimize":
            optimize_image(sys.argv[1])
        else:
            convert_image(sys.argv[1], action)