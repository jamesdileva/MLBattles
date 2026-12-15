import requests

# The URL pointing to our local running FastAPI server
server_url = "http://127.0.0.1:8000/api/v1/webhooks/donations"

# Replace this with your actual Twitch User ID string printed in the bot logs when you typed !register
MY_TWITCH_ID = "276684234" 

payload = {
    "twitch_id": MY_TWITCH_ID,
    "amount": 5.00,
    "message": "Here is $5, make my fighter look amazing!"
}

print(f"🚀 Dispatching mock webhook payload to local server gateway...")
response = requests.post(server_url, json=payload)

print(f"Status Code: {response.status_code}")
print(f"Server Response: {response.json()}")