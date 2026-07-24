"""
train_model.py
==============
Production-ready fake review detection model.

Dataset:
    Expects a CSV file named 'deceptive_reviews.csv' with two columns:
        - review : str  — the raw review text
        - label  : int  — 0 = Real, 1 = Fake

    Compatible with the "Gold Standard Deceptive Opinion Spam Corpus"
    (Ott et al., 2011 / Ott et al., 2013), which covers 800 hotel reviews
    equally split between truthful and deceptive (positive and negative).

Usage:
    python train_model.py               # trains, evaluates, and saves model
    python train_model.py --predict     # loads saved model and runs demo predictions

Model:
    TF-IDF Vectorizer (max 5 000 features, English stop-words removed)
    -> LinearSVC classifier (L2-regularised linear SVM)
"""

import argparse
import pickle
from pathlib import Path

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import accuracy_score, classification_report
from sklearn.model_selection import train_test_split
from sklearn.svm import LinearSVC

# --- Paths -------------------------------------------------------------------
BASE_DIR   = Path(__file__).resolve().parent
CSV_PATH   = BASE_DIR / "deceptive_reviews.csv"
MODEL_PATH = BASE_DIR / "models" / "fake_review_svc.pkl"

# --- Label map ---------------------------------------------------------------
LABEL_NAMES = {0: "Real", 1: "Fake"}


# --- 1. Data loading ---------------------------------------------------------
def load_data(csv_path: Path = CSV_PATH):
    """
    Load the CSV dataset and return (X, y) as pandas Series.

    Expected columns: 'review' (str) and 'label' (0/1).
    Raises FileNotFoundError when the file is missing.
    """
    if not csv_path.exists():
        raise FileNotFoundError(
            f"Dataset not found at: {csv_path}\n"
            "Please place 'deceptive_reviews.csv' in the same directory as this script.\n"
            "Each row must have columns: review (str), label (0=Real / 1=Fake)."
        )

    df = pd.read_csv(csv_path)

    # Validate expected columns
    required = {"review", "label"}
    missing  = required - set(df.columns)
    if missing:
        raise ValueError(
            f"CSV is missing required column(s): {missing}. "
            "Expected columns: 'review' and 'label'."
        )

    # Drop rows with null review text or invalid labels
    df = df.dropna(subset=["review", "label"]).copy()
    df["label"] = df["label"].astype(int)

    print(f"[data]  Loaded {len(df):,} rows  --  "
          f"{(df['label'] == 0).sum():,} real / {(df['label'] == 1).sum():,} fake")
    return df["review"], df["label"]


# --- 2. Train / evaluate -----------------------------------------------------
def train_and_evaluate():
    """
    Full training pipeline:
      1. Load CSV data.
      2. 80/20 stratified train-test split (random_state=42 for reproducibility).
      3. Fit TF-IDF vectorizer on training text only.
      4. Transform both splits.
      5. Train LinearSVC.
      6. Print accuracy + classification report.
      7. Persist vectorizer + classifier to disk.

    Returns the fitted (vectorizer, classifier) tuple.
    """
    X, y = load_data()

    # --- Split ---------------------------------------------------------------
    X_train, X_test, y_train, y_test = train_test_split(
        X, y,
        test_size=0.20,
        random_state=42,        # fixed seed -> reproducible splits
        stratify=y,             # preserve class balance in both splits
    )
    print(f"[split] Train: {len(X_train):,}  |  Test: {len(X_test):,}")

    # --- TF-IDF vectorisation ------------------------------------------------
    # stop_words='english' removes common function words that carry no signal.
    # max_features=5000 caps the vocabulary to keep the model compact and fast.
    vectorizer = TfidfVectorizer(
        stop_words="english",
        max_features=5_000,
    )
    X_train_vec = vectorizer.fit_transform(X_train)   # fit ONLY on training data
    X_test_vec  = vectorizer.transform(X_test)         # apply same transform to test

    print(f"[tfidf] Vocabulary size: {len(vectorizer.vocabulary_):,} terms")

    # --- LinearSVC -----------------------------------------------------------
    # LinearSVC is a fast, memory-efficient linear SVM ideal for text classification.
    # C=1.0 (default) balances margin width vs. training error.
    classifier = LinearSVC(
        C=1.0,
        max_iter=2_000,   # increased to ensure convergence on larger corpora
        random_state=42,
    )
    classifier.fit(X_train_vec, y_train)
    print("[model] LinearSVC trained successfully.")

    # --- Evaluate ------------------------------------------------------------
    y_pred   = classifier.predict(X_test_vec)
    accuracy = accuracy_score(y_test, y_pred)

    print("\n" + "=" * 60)
    print(f"  Overall Accuracy: {accuracy * 100:.2f}%")
    print("=" * 60)
    print(classification_report(
        y_test, y_pred,
        target_names=["Real (0)", "Fake (1)"],
        digits=4,
    ))

    # --- Persist -------------------------------------------------------------
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(MODEL_PATH, "wb") as fh:
        pickle.dump({"vectorizer": vectorizer, "classifier": classifier}, fh)
    print(f"[save]  Model saved -> {MODEL_PATH}")

    return vectorizer, classifier


# --- 3. Load saved model -----------------------------------------------------
def load_saved_model():
    """
    Load the persisted model artefacts from disk.
    Calls train_and_evaluate() first if the model file does not exist.
    """
    if not MODEL_PATH.exists():
        print("[warn]  No saved model found -- training a new one first.")
        return train_and_evaluate()

    with open(MODEL_PATH, "rb") as fh:
        bundle = pickle.load(fh)

    print(f"[load]  Model loaded from {MODEL_PATH}")
    return bundle["vectorizer"], bundle["classifier"]


# --- 4. Predict a single review ----------------------------------------------
def predict_review(review_text: str, vectorizer, classifier) -> None:
    """
    Helper function -- pass any raw review string and the model will print
    whether it predicts the review as 'Real' or 'Fake'.

    Args:
        review_text: The raw, unseen review string to classify.
        vectorizer:  The fitted TfidfVectorizer (already fitted on training data).
        classifier:  The trained LinearSVC model.
    """
    # Transform the single review using the *already fitted* vectorizer
    vec        = vectorizer.transform([review_text])
    prediction = classifier.predict(vec)[0]            # 0 or 1
    label_str  = LABEL_NAMES.get(prediction, "Unknown")

    print("-" * 60)
    print(f"  Review    : {review_text[:80]}{'...' if len(review_text) > 80 else ''}")
    print(f"  Prediction: -->  {label_str.upper()}")
    print("-" * 60)


# --- 5. Entry point ----------------------------------------------------------
if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Train or run predictions with the fake-review LinearSVC model."
    )
    parser.add_argument(
        "--predict",
        action="store_true",
        help="Skip training; load the saved model and run demo predictions only.",
    )
    args = parser.parse_args()

    if args.predict:
        vec, clf = load_saved_model()
    else:
        vec, clf = train_and_evaluate()

    # --- Demo predictions ----------------------------------------------------
    print("\n[demo]  Running sample predictions on new, unseen reviews:\n")

    sample_reviews = [
        # Likely REAL -- specific, balanced, contains concrete details
        "The battery lasted around 9 hours during my work day. The screen is sharp "
        "but slightly cool in tone. Build feels premium though the charger is a bit short.",

        # Likely FAKE -- overly positive, generic superlatives, no specifics
        "This is ABSOLUTELY the most amazing product I have ever purchased in my entire "
        "life! Best quality ever, best seller ever, 100% perfect in every single way!!!",

        # Likely REAL -- balanced with a minor complaint
        "Sound quality is good for the price but the ear cushions are a bit thin. "
        "Delivery was fast and packaging was intact. Would buy again.",

        # Likely FAKE -- formulaic praise with exclamations
        "Wow wow wow! Incredible product! Fantastic seller! Unbelievable packaging! "
        "Everyone must buy this right now -- total perfection!",
    ]

    for review in sample_reviews:
        predict_review(review, vec, clf)
