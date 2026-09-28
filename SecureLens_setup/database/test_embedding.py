from sentence_transformers import SentenceTransformer

model = SentenceTransformer('all-MiniLM-L6-v2')

sentences = ["기밀 문서 유출 탐지", "confidential data leakage detection"]
embeddings = model.encode(sentences)

print(embeddings.shape)
print(embeddings[0][:5])  # 앞 5개 값만 미리보기