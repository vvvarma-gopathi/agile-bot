import chromadb


client=chromadb.PersistentClient(path="app/chroma_bd/")
collection=client.get_or_create_collection(name="agilebot_collection")
