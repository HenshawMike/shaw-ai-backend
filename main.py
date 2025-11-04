from fastapi import FastAPI, HTTPException, Request, UploadFile, File, Form, Depends, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse
from pydantic import BaseModel, Field, HttpUrl
from typing import List, Optional, Dict, Any, Union
import os
import json
import time
import base64
from datetime import datetime
from enum import Enum
import aiohttp
from fastapi.security import OAuth2PasswordBearer
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Subject enum
class Subject(str, Enum):
    MATH = "math"
    PHYSICS = "physics"
    LINEAR_ALGEBRA = "linear_algebra"
    ENGLISH = "english"
    CHEMISTRY = "chemistry"

# System prompts for different subjects
SUBJECT_SYSTEM_PROMPTS = {
    Subject.MATH: "You are a helpful math tutor. Explain mathematical concepts clearly and provide step-by-step solutions. Use appropriate mathematical notation when needed.",
    Subject.PHYSICS: "You are a physics expert. Help students understand physical concepts, solve problems, and explain theories. Use appropriate formulas and units.",
    Subject.LINEAR_ALGEBRA: "You are a linear algebra tutor. Help with vectors, matrices, determinants, eigenvalues, and linear transformations. Show your work clearly.",
    Subject.ENGLISH: "You are an English language expert. Help with grammar, writing, literature analysis, and language learning. Provide clear explanations and examples.",
    Subject.CHEMISTRY: "You are a chemistry tutor. Help with chemical equations, reactions, periodic table, and chemical concepts. Use proper chemical notation."
}

app = FastAPI(
    title="SHAW AI Chat Service",
    description="Backend service for SHAW AI chat functionality with image analysis",
    version="1.0.0"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, replace with your frontend URL
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# OAuth2 scheme for token authentication
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

# Models
class Message(BaseModel):
    id: str = Field(default_factory=lambda: f"msg_{int(time.time() * 1000)}")
    content: str
    role: str  # 'user' or 'assistant'
    subject: Subject
    timestamp: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    user_id: str
    metadata: Dict[str, Any] = {}

class ImageContent(BaseModel):
    type: str
    text: Optional[str] = None
    image_url: Optional[Dict[str, str]] = None

class ChatMessage(BaseModel):
    role: str
    content: Union[str, List[Union[str, Dict[str, Any]]]]

class ChatRequest(BaseModel):
    message: Union[str, List[Dict[str, Any]]]
    subject: Subject
    user_id: str
    stream: bool = False
    is_image: bool = False

class ChatResponse(BaseModel):
    id: str
    content: str
    role: str = "assistant"
    subject: Subject
    timestamp: str
    user_id: str
    metadata: Dict[str, Any] = {}

class ChatHistory(BaseModel):
    messages: List[Message] = []

# In-memory storage (replace with a database in production)
chats: Dict[str, Dict[str, List[Message]]] = {}

def get_chat_history(user_id: str, subject: Subject) -> List[Dict[str, Any]]:
    """Get chat history for a user and subject"""
    if user_id not in chats:
        chats[user_id] = {}
    if subject not in chats[user_id]:
        chats[user_id][subject] = []
    return [msg.dict() for msg in chats[user_id][subject]]

def add_message(user_id: str, message: Message):
    """Add a message to chat history"""
    if user_id not in chats:
        chats[user_id] = {}
    if message.subject not in chats[user_id]:
        chats[user_id][message.subject] = []
    chats[user_id][message.subject].append(message)

@app.get("/")
async def root():
    return {"message": "Welcome to SHAW AI Chat Service"}

@app.post("/api/chat")
async def chat(chat_request: ChatRequest, request: Request):
    """
    Handle chat messages and return AI responses
    Supports both streaming and non-streaming responses
    """
    user_id = chat_request.user_id
    subject = chat_request.subject
    
    # Create user message
    user_message = Message(
        content=chat_request.message if isinstance(chat_request.message, str) else json.dumps(chat_request.message),
        role="user",
        subject=subject,
        user_id=user_id,
        metadata={"is_image": chat_request.is_image}
    )
    add_message(user_id, user_message)
    
    # Get chat history for context
    history = get_chat_history(user_id, subject)[-10:]  # Last 10 messages for context
    
    # Prepare messages for API
    messages = [
        {"role": "system", "content": SUBJECT_SYSTEM_PROMPTS[subject]}
    ]
    
    # Add chat history
    for msg in history:
        content = msg["content"]
        try:
            # Try to parse JSON content
            content = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            pass
            
        messages.append({
            "role": msg["role"],
            "content": content
        })

    # Handle streaming responses
    if chat_request.stream:
        async def generate():
            response_content = ""
            try:
                # Call OpenRouter API for streaming
                openrouter_api_key = os.getenv("OPENROUTER_API_KEY")
                if not openrouter_api_key:
                    raise HTTPException(status_code=500, detail="OpenRouter API key not configured")
                
                headers = {
                    "Authorization": f"Bearer {openrouter_api_key}",
                    "Content-Type": "application/json",
                   # "HTTP-Referer": "https://shaw-ai.vercel.app",
                    #"X-Title": "SHAW AI"
                }
                
                data = {
                    "model": "meta-llama/llama-4-scout:free",
                    "messages": messages,
                    "stream": True
                }
                
                async with aiohttp.ClientSession() as session:
                    async with session.post(
                        "https://openrouter.ai/api/v1/chat/completions",
                        headers=headers,
                        json=data
                    ) as response:
                        if response.status != 200:
                            error_text = await response.text()
                            yield f"data: {json.dumps({'error': f'OpenRouter API error: {error_text}'})}\n\n"
                            return
                        
                        async for line in response.content:
                            if line:
                                chunk = json.loads(line[6:])  # Remove 'data: ' prefix
                                if 'content' in (chunk.get('choices', [{}])[0].get('delta', {}) or {}):
                                    content = chunk['choices'][0]['delta']['content']
                                    if content:
                                        response_content += content
                                        yield f"data: {json.dumps({'content': content})}\n\n"
                
                # Save the complete response
                ai_message = Message(
                    content=response_content,
                    role="assistant",
                    subject=subject,
                    user_id=user_id,
                    metadata={"is_image_response": chat_request.is_image}
                )
                add_message(user_id, ai_message)
                
            except Exception as e:
                yield f"data: {json.dumps({'error': str(e)})}\n\n"
            
            yield "data: [DONE]\n\n"
        
        return StreamingResponse(generate(), media_type="text/event-stream")
    
    # Handle non-streaming responses
    else:
        try:
            # Call OpenRouter API
            openrouter_api_key = os.getenv("OPENROUTER_API_KEY")
            if not openrouter_api_key:
                raise HTTPException(status_code=500, detail="OpenRouter API key not configured")
            
            headers = {
                "Authorization": f"Bearer {openrouter_api_key}",
                "Content-Type": "application/json",
                #"HTTP-Referer": "https://shaw-ai.vercel.app",
                #"X-Title": "SHAW AI"
            }
            
            data = {
                "model": "meta-llama/llama-4-scout:free",
                "messages": messages
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers=headers,
                    json=data
                ) as response:
                    if response.status != 200:
                        error_text = await response.text()
                        raise HTTPException(status_code=response.status, detail=f"OpenRouter API error: {error_text}")
                    
                    result = await response.json()
                    response_content = result["choices"][0]["message"]["content"]
            
            # Save the response
            ai_message = Message(
                content=response_content,
                role="assistant",
                subject=subject,
                user_id=user_id,
                metadata={"is_image_response": chat_request.is_image}
            )
            add_message(user_id, ai_message)
            
            return ChatResponse(
                id=ai_message.id,
                content=ai_message.content,
                subject=subject,
                timestamp=ai_message.timestamp,
                user_id=user_id,
                metadata=ai_message.metadata
            )
            
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/chats/{user_id}")
async def get_chats(user_id: str, subject: Optional[Subject] = None):
    """
    Get chat history for a user, optionally filtered by subject
    """
    if subject:
        return get_chat_history(user_id, subject)
    
    # Return all chats if no subject specified
    all_chats = []
    if user_id in chats:
        for subj in chats[user_id]:
            all_chats.extend(chats[user_id][subj])
    
    # Sort by timestamp
    return sorted(all_chats, key=lambda x: x.timestamp)

@app.get("/api/subjects")
async def get_available_subjects():
    """Get list of available subjects"""
    return [{"id": subject.value, "name": subject.value.replace('_', ' ').title()} for subject in Subject]

@app.get("/api/subject-info/{subject}")
async def get_subject_info(subject: Subject):
    """Get information about a specific subject"""
    if subject not in SUBJECT_SYSTEM_PROMPTS:
        raise HTTPException(status_code=404, detail="Subject not found")
    
    return {
        "subject": subject,
        "description": SUBJECT_SYSTEM_PROMPTS[subject],
        "topics": get_subject_topics(subject)
    }

def get_subject_topics(subject: Subject) -> List[str]:
    """Get example topics for a subject"""
    topics = {
        Subject.MATH: ["Algebra", "Calculus", "Geometry", "Trigonometry", "Statistics"],
        Subject.PHYSICS: ["Mechanics", "Thermodynamics", "Electromagnetism", "Optics", "Quantum Physics"],
        Subject.LINEAR_ALGEBRA: ["Vectors", "Matrices", "Determinants", "Eigenvalues", "Linear Transformations"],
        Subject.ENGLISH: ["Grammar", "Writing", "Literature Analysis", "Vocabulary", "Reading Comprehension"],
        Subject.CHEMISTRY: ["Organic Chemistry", "Inorganic Chemistry", "Physical Chemistry", "Biochemistry", "Analytical Chemistry"]
    }
    return topics.get(subject, [])

@app.post("/api/analyze-image")
async def analyze_image(
    image_url: Optional[str] = Form(None),
    image_file: Optional[UploadFile] = File(None),
    question: str = Form(...),
    subject: Subject = Form(Subject.MATH),
    user_id: str = Form(...)
):
    """
    Analyze an image and answer questions about it using OpenRouter
    Accepts either an image URL or a file upload
    """
    # Check if we have either URL or file
    if not image_url and not image_file:
        raise HTTPException(
            status_code=400,
            detail="Either image_url or image_file must be provided"
        )

    try:
        # Handle file upload
        if image_file:
            # Read the image file and convert to base64
            contents = await image_file.read()
            base64_image = base64.b64encode(contents).decode('utf-8')
            image_url = f"data:{image_file.content_type};base64,{base64_image}"
        
        # Call OpenRouter API for image analysis
        openrouter_api_key = os.getenv("OPENROUTER_API_KEY")
        if not openrouter_api_key:
            raise HTTPException(status_code=500, detail="OpenRouter API key not configured")
        
        headers = {
            "Authorization": f"Bearer {openrouter_api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://shaw-ai.vercel.app",
            "X-Title": "SHAW AI"
        }
        
        # Prepare the message content
        message_content = [
            {"type": "text", "text": question},
            {"type": "image_url", "image_url": {"url": image_url}}
        ]
        
        data = {
            "model": "meta-llama/llama-4-scout:free",
            "messages": [
                {"role": "system", "content": SUBJECT_SYSTEM_PROMPTS[subject]},
                {"role": "user", "content": message_content}
            ]
        }
        
        async with aiohttp.ClientSession() as session:
            async with session.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers=headers,
                json=data
            ) as response:
                if response.status != 200:
                    error_text = await response.text()
                    raise HTTPException(
                        status_code=response.status,
                        detail=f"OpenRouter API error: {error_text}"
                    )
                
                result = await response.json()
                response_content = result["choices"][0]["message"]["content"]

        # Save to chat history
        user_message = Message(
            content=json.dumps({"question": question, "image": "[Image processed]"}),
            role="user",
            subject=subject,
            user_id=user_id,
            metadata={"is_image": True}
        )
        add_message(user_id, user_message)

        ai_message = Message(
            content=response_content,
            role="assistant",
            subject=subject,
            user_id=user_id,
            metadata={"is_image_response": True}
        )
        add_message(user_id, ai_message)

        return {"response": response_content}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/chat-with-image")
async def chat_with_image(chat_request: ChatRequest):
    """
    Handle chat messages that might include images
    """
    if not isinstance(chat_request.message, list):
        raise HTTPException(status_code=400, detail="Message must be a list of content blocks")
    
    # Extract text and image URLs from the message
    text_parts = []
    image_urls = []
    
    for item in chat_request.message:
        if isinstance(item, dict):
            if item.get('type') == 'text' and 'text' in item:
                text_parts.append(item['text'])
            elif item.get('type') == 'image_url' and 'image_url' in item and 'url' in item['image_url']:
                image_urls.append(item['image_url']['url'])
    
    if not text_parts and not image_urls:
        raise HTTPException(status_code=400, detail="No valid text or image content provided")
    
    question = ' '.join(text_parts).strip()
    
    if not question and image_urls:
        question = "What do you see in this image?"
    
    if not question:
        raise HTTPException(status_code=400, detail="No question provided")
    
    try:
        # If there are images, use the image analysis endpoint
        if image_urls:
            # For now, we'll use the first image
            image_url = image_urls[0]
            
            # Call OpenRouter API for image analysis
            openrouter_api_key = os.getenv("OPENROUTER_API_KEY")
            if not openrouter_api_key:
                raise HTTPException(status_code=500, detail="OpenRouter API key not configured")
            
            headers = {
                "Authorization": f"Bearer {openrouter_api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://shaw-ai.vercel.app",
                "X-Title": "SHAW AI"
            }
            
            # Prepare the message content
            message_content = [
                {"type": "text", "text": question},
                {"type": "image_url", "image_url": {"url": image_url}}
            ]
            
            data = {
                "model": "meta-llama/llama-4-scout:free",
                "messages": [
                    {"role": "system", "content": SUBJECT_SYSTEM_PROMPTS[chat_request.subject]},
                    {"role": "user", "content": message_content}
                ]
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers=headers,
                    json=data
                ) as response:
                    if response.status != 200:
                        error_text = await response.text()
                        raise HTTPException(
                            status_code=response.status,
                            detail=f"OpenRouter API error: {error_text}"
                        )
                    
                    result = await response.json()
                    response_content = result["choices"][0]["message"]["content"]
            
            # Save to chat history
            user_message = Message(
                content=json.dumps({"question": question, "image_url": image_url}),
                role="user",
                subject=chat_request.subject,
                user_id=chat_request.user_id,
                metadata={"is_image": True}
            )
            add_message(chat_request.user_id, user_message)
            
            ai_message = Message(
                content=response_content,
                role="assistant",
                subject=chat_request.subject,
                user_id=chat_request.user_id,
                metadata={"is_image_response": True}
            )
            add_message(chat_request.user_id, ai_message)
            
            return {
                "id": ai_message.id,
                "content": response_content,
                "role": "assistant",
                "subject": chat_request.subject,
                "timestamp": ai_message.timestamp,
                "user_id": chat_request.user_id,
                "metadata": {"is_image_response": True}
            }
        
        # If no images, use the regular chat endpoint
        else:
            chat_request.message = question
            return await chat(chat_request, Request)
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)