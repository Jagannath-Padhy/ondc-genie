# ONDC Commerce Genie

A production-ready conversational commerce platform built with ONDC (Open Network for Digital Commerce) integration, featuring semantic search, cart management, and natural language interactions powered by Google Gemini AI.

## Architecture

The system follows a clean domain-driven microservices architecture:

### **Package Structure**
- **`packages/ondc-core/`** - Core business domain (models, services)
- **`packages/ai-core/`** - AI/ML components (embeddings, search, chat)
- **`packages/shared/`** - Cross-cutting concerns (database, config)

### **Microservices**
- **Chat API** (Port 8000) - Conversational commerce interface
- **Catalog Service** (Port 8001) - Product search and management
- **Order Service** (Port 8002) - Cart and order processing

## Features

- 🛍️ **Semantic Product Search** - Natural language product discovery
- 🛒 **Cart Management** - Add, remove, and view cart items
- 📦 **Order Processing** - Create orders with delivery details
- 🤖 **Conversational AI** - Natural chat interactions with Gemini AI
- 🔍 **Vector Search** - Qdrant-powered semantic product matching
- 📊 **Session Management** - User session tracking with Redis/in-memory fallback

## Quick Start

### Prerequisites

```bash
# Install dependencies
pip install -r requirements.txt

# Set environment variables
export GEMINI_API_KEY="your-gemini-api-key"
export MONGODB_URL="mongodb://localhost:27017"
export QDRANT_URL="http://localhost:6333"
```

### Start Services

```bash
# Start all microservices (recommended)
python main.py --service all

# Or start individual services
python main.py --service chat      # Chat API only (Port 8000)
python main.py --service catalog   # Catalog Service only (Port 8001)
python main.py --service order     # Order Service only (Port 8002)
```

**System Status**: 🚀 **Production ONDC Data Integrated!**
- ✅ **Chat API** - Conversational interface ready
- ✅ **Catalog Service** - **69,418 live ONDC products** from MongoDB
- ⏸️ **Order Service** - Integration in progress

**Connected to ONDC Production Network** with real product data from 1,280+ providers!

## API Documentation

### Chat API Service (Port 8000)

#### Health Check
```bash
curl http://localhost:8000/health
```

**Response:**
```json
{
  "status": "healthy",
  "timestamp": "2025-08-25T21:00:00.000000",
  "connections": 0,
  "mcp_server": "running"
}
```

#### Chat Conversation
```bash
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "show me running shoes under $100",
    "session_id": "user123"
  }'
```

**Response:**
```json
{
  "response": "I found several running shoes under $100. Here are the top options: ...",
  "session_id": "user123",
  "timestamp": "2025-08-25T21:01:00.000000",
  "metadata": {
    "input_length": 35
  }
}
```

#### Session Management
```bash
# Get session history
curl http://localhost:8000/session/user123/history

# Clear session
curl -X DELETE http://localhost:8000/session/user123
```

#### WebSocket Connection
```javascript
const ws = new WebSocket('ws://localhost:8000/ws/user123');
ws.send(JSON.stringify({
  message: "I want to buy shoes",
  session_id: "user123"
}));
```

### Catalog Service API (Port 8001)

#### Health Check
```bash
curl http://localhost:8001/health
```

**Response:**
```json
{
  "status": "healthy",
  "service": "catalog"
}
```

#### Product Search
```bash
curl -X POST http://localhost:8001/search \
  -H "Content-Type: application/json" \
  -d '{
    "query": "comfortable running shoes",
    "limit": 10,
    "filters": {
      "price_max": 100,
      "category": "footwear"
    }
  }'
```

**Response:**
```json
{
  "results": [
    {
      "id": "prod_123",
      "name": "Nike Air Max 90",
      "price": 85.99,
      "description": "Comfortable running shoe with air cushioning",
      "category": "footwear",
      "similarity_score": 0.89
    }
  ],
  "count": 1
}
```

#### Sync Catalog
```bash
# Sync MongoDB catalog to vector store
curl http://localhost:8001/sync
```

**Response:**
```json
{
  "status": "success",
  "message": "Catalog synced successfully"
}
```

### Order Service API (Port 8002)

#### Health Check
```bash
curl http://localhost:8002/health
```

**Response:**
```json
{
  "status": "healthy",
  "service": "order"
}
```

#### Cart Operations
```bash
# Add to cart
curl -X POST http://localhost:8002/cart/add \
  -H "Content-Type: application/json" \
  -d '{
    "session_id": "user123",
    "product_id": "prod_456",
    "quantity": 2
  }'

# Get cart
curl http://localhost:8002/cart/user123

# Remove from cart
curl -X DELETE http://localhost:8002/cart/user123/prod_456
```

#### Order Creation
```bash
curl -X POST http://localhost:8002/orders/create \
  -H "Content-Type: application/json" \
  -d '{
    "session_id": "user123",
    "delivery_address": {
      "street": "123 Main St",
      "city": "Bangalore",
      "pincode": "560001"
    }
  }'
```

## Chat Examples

### Product Discovery
```bash
# Natural language search
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "I need comfortable shoes for jogging", "session_id": "user1"}'

# Category browsing
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "show me electronics under 500 rupees", "session_id": "user1"}'

# Brand-specific search
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "any Nike products available?", "session_id": "user1"}'
```

### Cart Operations
```bash
# Add to cart
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "add that blue shirt to my cart", "session_id": "user1"}'

# View cart
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "what is in my cart?", "session_id": "user1"}'

# Remove from cart
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "remove the shoes from my cart", "session_id": "user1"}'
```

### Order Creation
```bash
# Create order
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "checkout my cart and deliver to my home address",
    "session_id": "user1"
  }'

# Order with specific address
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{
    "message": "place order and deliver to: 123 Main St, Bangalore 560001",
    "session_id": "user1"
  }'
```

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `GEMINI_API_KEY` | Google Gemini API key | Required |
| `MONGODB_URL` | MongoDB connection string | `mongodb://localhost:27017` |
| `QDRANT_URL` | Qdrant vector database URL | `http://localhost:6333` |
| `REDIS_URL` | Redis connection string | `redis://localhost:6379` |
| `DATABASE_NAME` | MongoDB database name | `ondc_commerce` |
| `COLLECTION_NAME` | MongoDB collection name | `products` |

## Data Models

### Product Schema
```json
{
  "_id": "ObjectId",
  "item_name": "string",
  "item_id": "string", 
  "price": "number",
  "description": "string",
  "category": "string",
  "provider_name": "string",
  "provider_id": "string",
  "location": {
    "city": "string",
    "state": "string"
  },
  "availability": "boolean"
}
```

### Cart Item Schema
```json
{
  "product_id": "string",
  "quantity": "number",
  "added_at": "datetime"
}
```

### Order Schema
```json
{
  "order_id": "string",
  "items": [
    {
      "product_id": "string",
      "quantity": "number",
      "price": "number"
    }
  ],
  "total_amount": "number",
  "delivery_address": "object",
  "status": "string",
  "created_at": "datetime"
}
```

## Development

### Project Structure
```
ondc-genie/
├── packages/
│   ├── ondc-core/          # Core business domain
│   │   ├── models/         # Domain models (Product, Cart, Order)
│   │   ├── services/       # Business logic services
│   │   └── repositories/   # Data access interfaces
│   ├── ai-core/            # AI/ML components
│   │   ├── search/         # Vector search & embeddings
│   │   ├── chat/          # Conversational AI
│   │   └── embeddings/    # Text embedding services
│   └── shared/            # Cross-cutting concerns
│       ├── database/      # Database connections
│       ├── config/        # Configuration management
│       └── monitoring/    # Logging & metrics
├── services/
│   ├── chat-api/          # Chat API service
│   ├── catalog-service/   # Product catalog service
│   └── order-service/     # Order management service
├── main.py               # Service launcher
└── requirements.txt      # Dependencies
```

### Running Tests
```bash
# Run all tests
python -m pytest tests/

# Run specific test file
python -m pytest tests/test_chat_api.py

# Run with coverage
python -m pytest --cov=services tests/
```

### Database Setup

#### MongoDB Setup
```bash
# Start MongoDB
mongod --dbpath ./data/db

# Import sample data (if available)
mongoimport --db ondc_commerce --collection products --file data/products.json
```

#### Qdrant Setup
```bash
# Start Qdrant with Docker
docker run -p 6333:6333 qdrant/qdrant

# Or install locally
pip install qdrant-client
```

## Monitoring & Logging

All services include structured logging with timestamps and service identifiers:

```bash
# View chat backend logs
tail -f apps/chat-backend/logs/service.log

# View RAG service logs  
tail -f apps/rag-service/logs/service.log

# View all logs
tail -f **/*.log
```

## Performance

- **Search Response Time**: < 500ms for semantic product search
- **Chat Response Time**: < 2s for complex conversational queries
- **Concurrent Users**: Supports 100+ concurrent chat sessions
- **Vector Search**: Sub-100ms similarity search on 10K+ products

## Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## License

This project is licensed under the MIT License - see the LICENSE file for details.

## Support

For support and questions:
- Create an issue in the GitHub repository
- Email: support@example.com
- Documentation: [Wiki](https://github.com/your-repo/wiki)