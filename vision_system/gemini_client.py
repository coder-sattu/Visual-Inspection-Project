# vision_system/gemini_client.py
import os
import google.generativeai as genai
from PIL import Image
import io
import cv2

try:
    genai.configure(api_key=os.environ["GOOGLE_API_KEY"])
    print("Gemini API key configured successfully.")
except Exception as e:
    print(f"Error configuring Gemini API: {e}. Make sure your .env file is set up correctly.")

model = genai.GenerativeModel("gemini-2.5-pro")

def analyze_image_with_prompt(cv_image, prompt_text):
    """
    Sends an image and a prompt to the Gemini API and returns the text response.
    """
    if cv_image is None or not cv_image.any():
        return "Error: Empty image received."
    
    try:
        is_success, buffer = cv2.imencode(".jpg", cv_image)
        if not is_success:
            return "Error: Could not encode image."

        pil_image = Image.open(io.BytesIO(buffer))
        response = model.generate_content([prompt_text, pil_image])
        return response.text.strip()
        
    except Exception as e:
        error_message = f"An error occurred with the Gemini API: {e}"
        print(error_message)
        return "Error: API communication failed."