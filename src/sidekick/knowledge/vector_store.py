
import chromadb
from pathlib import Path
from chromadb.utils import embedding_functions

class VectorStore:
    def __init__(self):
        db_path = Path("data/chrome")
        db_path.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(
            path=str(db_path)
        )

        self.embedding_function = (
            embedding_functions.DefaultEmbeddingFunction()
        )

        self.collection = self.client.get_or_create_collection(
            name="sidekick_knowledge",
            embedding_function=self.embedding_function
        )

    def add_documents(
        self,
        chunks: list[str],
        filename: str
    ) -> None:
        if not chunks:
            raise ValueError("No document chunks supplied")

        ids = [
            f"{filename}_{index}"
            for index in range(len(chunks))
        ]

        metadatas = [
            {
                "source": filename,
                "chunk_number": index
            }
            for index in range(len(chunks))
        ]

        self.collection.upsert(
            ids=ids,
            documents=chunks,
            metadatas=metadatas
        )

    def search(
        self,
        query: str,
        n_results: int = 3
    ) -> list[dict]:

        if not query.strip():
            raise ValueError("Search query cannot be empty")

        if n_results <= 0:
            raise ValueError("n_results must be positive")

        if self.collection.count() == 0:
            return []

        results = self.collection.query(
            query_texts=[query],
            n_results=min(n_results, self.collection.count())
        )

        output = []

        for index, document in enumerate(results["documents"][0]):
            output.append({
                "text": document,
                "metadata": results["metadatas"][0][index],
                "distance": results["distances"][0][index]
            })

        return output
