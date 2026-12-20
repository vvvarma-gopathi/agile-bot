from celery_app import celery_app
import time
from app.chroma_db.chromadb import collection

@celery_app.task
def create_project_embeddings(project_id:str,project_name,project_description,owner_id):
    collection.add(
        documents=[f"project_id={project_id} project_name={project_name} project_description={project_description}"],
        metadatas=[{"project_id":f"{project_id}","project_name":f"{project_name}","owner_id":f"{owner_id}"}],
        ids=[project_id]

    )
    print("project embeddings successfully saved in vector db")

@celery_app.task
def create_epic_embedding(project_id,epic_id,owner_id,epic_name,epic_description):
    collection.add(
        documents=[f"project_id of the epic is={project_id}, owner who created epic={owner_id}, Name of the epic={epic_name}, description of the epic={epic_description}"],
        metadatas=[{"project_id":f"{project_id}","epic_id":f"{epic_id}","owner_id":f"{owner_id}","epic_name":epic_name,"epic_description":epic_description}],
        ids=[str(epic_id)]
    )
    print("epic embeddings successfully saved in vector db")

