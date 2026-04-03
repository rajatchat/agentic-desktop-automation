"""Native macOS desktop wrapper using pywebview.

Launches the web frontend in a native macOS window.
Requires: pip install pywebview
"""

import os
import webview

FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "web")

if __name__ == "__main__":
    window = webview.create_window(
        title="Desktop Agent",
        url=os.path.join(FRONTEND_DIR, "index.html"),
        width=750,
        height=620,
        min_size=(500, 400),
        text_select=True,
    )
    webview.start(debug=False)
