import chromadb

client = chromadb.Client()
collection = client.create_collection("test_collection")

collection.add(
    documents=["안녕하세요", "이것은 테스트 문서입니다"],
    ids=["doc1", "doc2"]
)

results = collection.query(query_texts=["안녕"], n_results=1)
print(results)