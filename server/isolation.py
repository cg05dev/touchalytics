import os
import joblib
import numpy as np
import firebase_admin
from flask import Flask, request, jsonify
from firebase_admin import credentials, db, initialize_app
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
app = Flask(__name__)
# Where to store user models
MODEL_DIR = "user_models"
if not os.path.exists(MODEL_DIR):
    os.makedirs(MODEL_DIR)
#Make sure we dont train if enrollment is not done, even if a user is in the database
MIN_SWIPES = 50
#Features used for training and authentication
REQUIRED_FEATURES = [
    'averageDirection', 'averageVelocity', 'directionEndToEnd',
    'pairwiseVelocityPercentile', 'startX', 'startY', 'stopX', 'stopY', 'strokeDuration'
]
#Firebase Initialization
if not firebase_admin._apps:
    cred = credentials.Certificate("firebase_service_key.json")
    initialize_app(cred, {
        'databaseURL': 'https://touchalytics-e2b52-default-rtdb.firebaseio.com/'
    })
def train_individual_models(force=False):
    print("--- STARTING TRAINING CHECK ---")
    data = db.reference('/').get() or {}

    #Handle Firebase returning a list or a dict, was an issue sometimes with the return
    if isinstance(data, list):
        iterable_data = enumerate(data)
    else:
        iterable_data = data.items()

    for uid, swipes in iterable_data:
        if swipes is None:
            continue
        model_path = os.path.join(MODEL_DIR, f"user_{uid}.joblib")
        # Train if model doesn't exist or we called a train
        if isinstance(swipes, dict) and len(swipes) >= MIN_SWIPES:
            if not os.path.exists(model_path) or force:
                print(f"User: {uid} | Action: Training | Samples: {len(swipes)}")
                # Convert swipe dictionary -> matrix
                X = np.array([[s[k] for k in REQUIRED_FEATURES] for s in swipes.values()])
                # Scale the data specifically for this user
                scaler = StandardScaler()
                X_scaled = scaler.fit_transform(X)
                # Train Isolation Forest
                # allow for 10% to be  outliers with the small movement diffs
                model = IsolationForest(contamination=0.1, random_state=42)
                model.fit(X_scaled)
                joblib.dump((model, scaler), model_path)
            else:
                print(f"User: {uid} | Action: Skip (Model exists)")
        else:
            count = len(swipes) if swipes else 0
            print(f"User: {uid} | Action: Skip (Insufficient data: {count}/{MIN_SWIPES})")

    print("--- TRAINING CHECK COMPLETE ---\n")
@app.route('/retrain', methods=['POST'])
def manual_retrain():
    #Called by the Android app after the 50th swipe, when enrollment is done,
    #only in my cusotm version of the android app, but I was not to include it
    train_individual_models(force=True)
    return jsonify({"match": True, "message": "Models updated successfully"}), 200
@app.route('/authenticate/<userID>', methods=['POST'])
def authenticate(userID):
    #Check data given agianst model
    swipe_data = request.json
    model_path = os.path.join(MODEL_DIR, f"user_{userID}.joblib")
    #If the app asks for a user that hasn't been trained yet, try a quick scan
    if not os.path.exists(model_path):
        train_individual_models()
        if not os.path.exists(model_path):
            return jsonify({"match": False, "message": "No profile found"}), 404
    #Load the specific model for the user
    model, scaler = joblib.load(model_path)
    try:
        raw_values = [swipe_data[k] for k in REQUIRED_FEATURES]
        input_vec = np.array([raw_values])
        input_scaled = scaler.transform(input_vec)
    except Exception as e:
        print(f"Data Error: {e}")
        return jsonify({"match": False, "message": "Invalid data format"}), 400
    #1 is a match, -1 is an anomaly
    prediction = model.predict(input_scaled)[0]
    is_match = bool(prediction == 1)

    print(f"Auth Request: User {userID} | Result: {'MATCH' if is_match else 'DENIED'}")
    return jsonify({
        "match": is_match,
        "message": "Access Granted" if is_match else "Identity Denied"
    }), 200

if __name__ == '__main__':
    # Initial check on server startup
    train_individual_models()
    app.run(host='0.0.0.0', port=5000, debug=True)
