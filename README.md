Simple Python based GUI tool for both `Fastboot` and `ADB`. Was built as an experiment for self use to speed up my own workflow.

# Requirements
- Python3
- Tkinter (`sudo apt install python3-tk`)
- Platform-tools
- Whatever USB drivers you need (Google USB driver package recommended)

Or if you want a click to run the applet
-# x86_64 Linux only!
- `glibc 2.39` or newer

# Setup guide
1. Ensure Python and Tkinter are installed and working
2. Run from terminal `python3 ~/path/to/file/droid_tool.py` 
3. Set your `platform-tools` path and test whether it can communicate

For the pre packaged applet only
- Download and save it somewhere safe
- `tar -xzf ~/path/to/tarball/droid-tool-linux-x86_64.tar.gz -C`
- Find the extracted `droid-tool` executable and run it

<img width="1022" height="881" alt="Screenshot_20261224_053449" src="https://github.com/user-attachments/assets/0ef7d4f1-475c-4a44-b067-9d91db779a99" />

This Python applet runs on Windows, Linux and macOS, packaged applet is Linux only! 
No warranty or support, provided as is and you as the end user are responsible for any damage done to your device from misuse!

This project is free to use and modify.
