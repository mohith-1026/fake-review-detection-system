# ReviewPulse — AI-Powered Fake Review Detection

ReviewPulse is a web-based fake review detection and product review analysis system designed to identify potentially suspicious reviews on e-commerce product pages.

Users can submit a product URL, automatically extract available product information and reviews, analyze review authenticity using machine learning, and explore the results through an interactive dashboard.

## Live Demo
🌐 **Live Website:** https://fake-review-detection-systemss.onrender.com/login

---
## Features

- **Product URL Analysis** — Analyze supported e-commerce product pages directly from a URL.
- **Automated Review Extraction** — Extract available customer review text from product pages.
- **Machine Learning Classification** — Classify individual reviews as likely real or likely fake.
- **Risk Score Generation** — Calculate an overall review authenticity risk score.
- **Product Metadata Extraction** — Automatically retrieve product name, marketplace, and product image.
- **Live Analysis Progress** — Display progress while the product page and reviews are being processed.
- **Analysis History** — Store previous product scans for later access.
- **Similar Product Discovery** — Find related marketplace products with product names, images, and links.
- **Analytics Dashboard** — View scan statistics and review authenticity trends.
- **CSV Export** — Export analysis reports for further analysis.
- **User Authentication** — Individual user accounts with personalized scan history.
- **Responsive Dashboard** — Clean interface for analysis, history, analytics, recommendations, and settings.

---

## How It Works

1. The user submits an e-commerce product URL.
2. ReviewPulse retrieves the product page.
3. Product metadata such as the product name, marketplace, and image is extracted.
4. Review text candidates are extracted from the page.
5. Extracted reviews are passed to the machine-learning classifier.
6. Each review receives an authenticity prediction and confidence score.
7. The application calculates an overall product risk score.
8. Results are stored and displayed on the dashboard.
9. Users can access previous scans, analytics, and similar-product recommendations.

---

## Machine Learning

ReviewPulse uses a text-classification pipeline based on:

- **TF-IDF Vectorization**
- **Linear Support Vector Classification (LinearSVC)**
- **CalibratedClassifierCV**
- **Scikit-learn Pipeline**

Review text is transformed into numerical TF-IDF features before being passed to the classifier.

Probability calibration is used to provide confidence scores for the predictions.

> **Note:** ReviewPulse provides an estimated authenticity assessment based on available review text and machine-learning predictions. A prediction should not be interpreted as definitive proof that a review is fraudulent or genuine.

---

## Technology Stack

### Backend

- Python
- Flask
- Flask-SocketIO
- SQLite

### Machine Learning

- Scikit-learn
- TF-IDF Vectorization
- LinearSVC
- CalibratedClassifierCV

### Web Scraping & Data Extraction

- Requests
- BeautifulSoup

### Frontend

- HTML5
- CSS3
- JavaScript
- Jinja2

### Development & Deployment

- Git
- GitHub

---

## Project Structure

```text
fake-review-detection-system/
├── app.py
├── fake_review_model.py
├── job_queue.py
├── cache_store.py
├── config.py
├── requirements.txt
├── README.md
│
├── templates/
│   ├── base.html
│   ├── compare.html
│   └── ...
│
└── static/
    ├── style.css
    ├── logo.svg
    └── ...
```

---

## Installation

### 1. Clone the Repository

```bash
git clone https://github.com/mohith-1026/fake-review-detection-system.git
cd fake-review-detection-system
```

### 2. Create a Virtual Environment

#### Windows

```bash
python -m venv .venv
.venv\Scripts\activate
```

#### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Dependencies

```bash
python -m pip install -r requirements.txt
```

---

## Running the Application Locally

Start the application:

```bash
python app.py
```

Then open the application in your browser:

```text
http://127.0.0.1:5000
```

---

## Application Workflow

```text
Product URL
     │
     ▼
Marketplace Page Fetching
     │
     ▼
Product Metadata Extraction
     │
     ▼
Review Extraction
     │
     ▼
Text Processing
     │
     ▼
TF-IDF Feature Extraction
     │
     ▼
Machine Learning Classification
     │
     ▼
Real / Fake Review Predictions
     │
     ▼
Overall Risk Score
     │
     ▼
Dashboard
     │
     ├── History
     ├── Analytics
     ├── Similar Products
     └── CSV Export
```

---

## Similar Product Recommendations

ReviewPulse provides related product recommendations based on the currently selected or previously analyzed product.

For supported marketplaces, recommendations can include:

- Product name
- Product image
- Product link
- Related marketplace products

Previously analyzed products may also be recommended based on matching product information and scan history.

---

## Analytics

The analytics section provides an overview of previously analyzed products and review-authenticity results.

It helps users understand patterns across their scans using information such as:

- Number of scans
- Fake and real review counts
- Product risk scores
- Review-analysis statistics
- Historical analysis data

---

## Analysis History

Completed product analyses are stored so users can revisit previous results without losing their scan history.

Stored reports can be used for:

- Reviewing previous analyses
- Selecting reference products
- Generating similar-product recommendations
- Building analytics
- Exporting report data

---

## CSV Export

ReviewPulse supports exporting analysis information as CSV files, making it easier to use the generated results for:

- Further data analysis
- Academic project documentation
- Reporting
- Spreadsheet analysis

---

## Limitations

E-commerce websites frequently modify their page structure and may restrict automated requests. Therefore, product metadata and review extraction availability can vary between marketplaces and individual product pages.

The accuracy of the machine-learning classifier also depends on the quality and diversity of its training data.

Predictions should be treated as analytical assistance rather than definitive fraud determinations.

---

## Future Enhancements

Potential future improvements include:

- Training with larger real-world review datasets
- Transformer-based NLP models
- Sentiment analysis
- Reviewer-behavior analysis
- Explainable AI for suspicious-review predictions
- Additional e-commerce marketplace integrations
- Advanced recommendation algorithms
- Improved analytics and visualizations
- REST API support
- More scalable production deployment

---

## Security & Privacy

ReviewPulse processes publicly accessible product-page information submitted through product URLs.

Production credentials, API keys, database credentials, and secret keys should be stored securely using environment variables and should never be committed directly to the repository.

---

## Disclaimer

This project is intended for **educational, research, and analytical purposes**.

Predictions generated by ReviewPulse are model-based estimates and should not be considered conclusive evidence that a review, reviewer, seller, or product is fraudulent.

---

## Repository

GitHub Repository:

https://github.com/mohith-1026/fake-review-detection-system

---

## Author

**Mohith**

B.Tech — Computer Science Engineering & Data Science  
Presidency University, Bengaluru

---

## License

This project is intended for academic and educational use.

---

<p align="center">
  <strong>ReviewPulse</strong><br>
  AI-Powered Product Review Authenticity Analysis
</p>