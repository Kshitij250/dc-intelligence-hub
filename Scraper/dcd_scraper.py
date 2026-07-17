import requests
from bs4 import BeautifulSoup

url = "https://www.yotta.com/newsroom"

headers = {
    "User-Agent": "Mozilla/5.0"
}

response = requests.get(
    url,
    headers=headers
)

print("Status Code:", response.status_code)

soup = BeautifulSoup(
    response.text,
    "html.parser"
)

print("Page Title:")
print(soup.title.text)