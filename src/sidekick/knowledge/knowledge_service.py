from sidekick.knowledge.document_loader import DocumentLoader
from sidekick.knowledge.vector_store import VectorStore


class KnowledgeService:
    def __init__(self):
        self.document_loader = DocumentLoader()
        self.vectorstore = VectorStore()

    def ingest_document(self, file_path:str):
        document = self.document_loader.load_document(file_path)
        chunks = self.document_loader.split_text(document["text"])
        self.vector_store.add_documents(
            chunks=chunks,
            filename=document["filename"]
        )

        return {
            "success": True,
            "filename": document["filename"],
            "chunks_created": len(chunks)
        }
    def retrieve_context(
        self,
        query: str,
        n_results: int = 3
    ) -> dict:

        results = self.vector_store.search(
            query=query,
            n_results=n_results
        )

        formatted_results = []
        for result in results:
            metadata = result["metadata"]

            formatted_results.append({
                "text": result["text"],
                "source": metadata["source"],
                "chunk_number": metadata["chunk_number"]
            })

        return {
            "query": query,
            "results": formatted_results
        }


