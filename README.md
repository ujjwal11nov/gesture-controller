# 🖐️ Gesture-Controlled Computer Interface

A robust, highly accurate computer interface that lets you control your Windows PC entirely through hand gestures using your webcam. Built with Python, MediaPipe, and OpenCV.

## ✨ Features

1. **🖱️ Mouse Move**: Raise your **Index Finger** to control the cursor. Uses Adaptive EMA smoothing for precise targeting and fast sweeps.
2. **🖱️ Left Click**: **Pinch** your Thumb and Index finger together.
3. **↕️ Joystick Scroll**: Raise your **Index & Middle Fingers** and move your hand up or down to scroll continuously.
4. **📱 App Switcher**: Raise your **Middle & Ring Fingers** and move your hand left or right to `Alt+Tab` through your open applications.
5. **🔊 Volume Control**: Make a **"Rock On" sign 🤘** (Index + Pinky up). The distance between your Thumb and Index finger maps directly to your system volume (0% to 100%).

## ⚙️ Setup & Installation

1. Clone or download this repository.
2. Ensure you have Python installed.
3. Install the required dependencies:

```bash
pip install -r requirements.txt
```

## 🚀 How to Run

Simply execute the script. On its first run, it will automatically download the required Google MediaPipe AI model (~10MB) directly to your folder.

```bash
python gesture_controller.py
```

*To quit the application, press the `Q` key.*

## 🛠️ Technology Stack
* **MediaPipe Tasks API**: Runs in `VIDEO` mode utilizing Google's built-in temporal filtering to eliminate jitter.
* **OpenCV**: Handles the webcam feed and draws the Heads-Up Display (HUD).
* **PyAutoGUI**: Handles mouse movements, scrolling, and keyboard hotkeys.
* **PyCaw**: Directly interfaces with the Windows Audio Session API to control system master volume natively.
