from pathlib import Path


class DocumentLoader:
    def load_document(self, file_path: str) -> dict:
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(
                f"Document not found: {file_path}"
            )
        if path.suffix.lower() != ".txt":
            raise ValueError("Only .txt files are supported")
        
        text = path.read_text(encoding="utf-8")

        if not text.strip():
            raise ValueError("Document cannot be empty")

        return {
            "filename": path.name,
            "text": text
        }

    def split_text(self,text: str,chunk_size: int = 300,overlap: int = 50) -> list[str]:
        if not text.strip():
            raise ValueError("Text cannot be empty")

        if chunk_size <= 0:
            raise ValueError("Chunk size must be positive")

        if overlap < 0 or overlap >= chunk_size:
            raise ValueError(
                "Overlap must be non-negative and smaller than chunk size"
            )

        chunks = []
        start = 0

        while start < len(text):
            end = start + chunk_size

            chunks.append(text[start:end])

            start += chunk_size - overlap

        return chunks

        

        
