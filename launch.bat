@echo off
:: HumanType launcher — installs pynput if needed, then runs the app.

python -c "from pynput.keyboard import Key, Controller" 2>nul
if errorlevel 1 (
    echo Installing pynput...
    pip install pynput --quiet
    if errorlevel 1 (
        echo Warning: could not install pynput automatically. Run: pip install pynput
    )
)

python "%~dp0humantype.py"
