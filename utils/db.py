import os
from dotenv import load_dotenv
from pymongo import MongoClient

# Load environment variables from .env file
load_dotenv()

# --- Database Connection ---
# Fetch the connection string from environment variables
MONGO_URI = os.getenv("MONGO_URI")

# Check if the MONGO_URI is set
if not MONGO_URI:
    raise ValueError("No MONGO_URI found in environment variables. Please set it in your .env file.")

# Create a client to connect to your MongoDB instance
client = MongoClient(MONGO_URI)

# --- Specify your database and collection ---
# Replace 'your_database_name' and 'your_collection_name' with your actual names
db = client.get_database("BotNation")
collection = db.get_collection("state_store")


def add_document(userId: str, channelId: str, threadId: str, content: str, state: str) -> str:
    """
    Adds a new document to the specified MongoDB collection.

    Args:
        userId (str): The ID of the user.
        channelId (str): The ID of the Discord channel.
        threadId (str): The ID of the Discord thread.
        content (str): The content of the message or document.
        state (str): The current state of the document (e.g., 'open', 'closed').

    Returns:
        str: The unique ID (_id) of the newly inserted document.
    """
    try:
        document = {
            "userId": userId,
            "channelId": channelId,
            "threadId": threadId,
            "content": content,
            "state": state
        }
        
        # Insert the document into the collection
        result = collection.insert_one(document)
        print(f"Successfully added document with ID: {result.inserted_id}")
        return str(result.inserted_id)
        
    except Exception as e:
        print(f"An error occurred while adding the document: {e}")
        return None


def get_document(userId: str, channelId: str, threadId: str) -> dict:
    """
    Retrieves a single document from the collection based on user, channel, and thread IDs.

    Args:
        userId (str): The ID of the user to search for.
        channelId (str): The ID of the channel to search for.
        threadId (str): The ID of the thread to search for.

    Returns:
        dict: The document matching the criteria, or None if not found.
    """
    try:
        query = {
            "userId": userId,
            "channelId": channelId,
            "threadId": threadId
        }
        
        # Find one document that matches the query
        print(query)
        document = collection.find_one(query)
        
        if document:
            print(document["content"])
            print(f"Successfully found document: {document}")
        else:
            print("No document found matching the criteria.")
            
        return document
        
    except Exception as e:
        print(f"An error occurred while retrieving the document: {e}")
        return None


def update_document(userId: str, channelId: str, threadId: str, *, state: str = None, content: str = None) -> dict:
    """
    Update the state and/or content of a document identified by userId, channelId, and threadId.

    Args:
        userId (str): The ID of the user.
        channelId (str): The ID of the channel.
        threadId (str): The ID of the thread.
        state (str, optional): New state to set for the document.
        content (str, optional): New content to set for the document.

    Returns:
        dict: The updated document if the update succeeded, or None if no document was found or an error occurred.
    """
    try:
        query = {
            "userId": userId,
            "channelId": channelId,
            "threadId": threadId,
        }

        updates = {}
        if state is not None:
            updates["state"] = state
        if content is not None:
            updates["content"] = content

        if not updates:
            print("No updates provided to update_document().")
            return None

        result = collection.update_one(query, {"$set": updates})

        if result.matched_count == 0:
            print("No document matched the given identifiers. No update performed.")
            return None

        # Return the updated document
        updated = collection.find_one(query)
        print(f"Successfully updated document: {updated}")
        return updated

    except Exception as e:
        print(f"An error occurred while updating the document: {e}")
        return None

# --- Example Usage ---
if __name__ == "__main__":
    # Example: Adding a document
    # new_doc_id = add_document(
    #     userId="user123",
    #     channelId="channel456",
    #     threadId="thread789",
    #     content="This is the first message in the thread.",
    #     state="open"
    # )

    # Example: Retrieving the document we just added
    # if new_doc_id:
    retrieved_doc = get_document(
        userId=786184303029387304,
        channelId=1409090226801868852,
        threadId=1409162839775510679
    )