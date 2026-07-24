# Fake Review Detector



This project is a simple web app for detecting suspicious review patterns on shopping product pages.



## Features

- Paste a product URL

- The app fetches review-like text from the page

- A lightweight ML-style heuristic classifier labels each sample as likely fake or likely real

- The interface shows a summary of the overall review pattern



## Run locally

1. Open the project folder

2. Install dependencies:

   ```bash

   python -m pip install -r requirements.txt

   ```

3. Start the app:

   ```bash

   python app.py

   ```

4. Open http://127.0.0.1:5000 in your browser



## Notes

- This version uses a lightweight heuristic-based classifier that works without heavy ML packages.

- For production use, you can later replace it with a real dataset-trained model and integrate with actual shopping platforms.

