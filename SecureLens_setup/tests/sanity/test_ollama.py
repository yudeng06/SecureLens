import ollama

response = ollama.chat(model='llama3', messages=[
    {'role': 'user', 'content': '안녕, 짧게 인사해줘'}
])
print(response['message']['content'])