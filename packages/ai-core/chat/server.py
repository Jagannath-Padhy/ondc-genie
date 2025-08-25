"""Core MCP Server Implementation"""

import asyncio
import json
import logging
from typing import Dict, Any, List, Callable, Optional
import google.generativeai as genai
from datetime import datetime

from packages.ondc_core.models import ChatMessage, ChatResponse, SessionHistory
from .session_manager import SessionManager
from .tools import MCPTools


logger = logging.getLogger(__name__)


class MCPServer:
    """Model Context Protocol Server for Order Journey"""
    
    def __init__(self, gemini_api_key: str = None):
        """Initialize MCP Server"""
        self.session_manager = SessionManager()
        self.tools = MCPTools(self.session_manager)
        self.gemini_api_key = gemini_api_key or "AIzaSyAH-NuxVZR3urnG2_PZRGffQsMjTfZeAHQ"
        
        # Configure Gemini
        genai.configure(api_key=self.gemini_api_key)
        self.model = genai.GenerativeModel('gemini-1.5-flash')
        
        # Tool registry
        self._tool_registry: Dict[str, Callable] = {}
        self._tool_schemas: Dict[str, Dict] = {}
        
        # Initialize tools
        self._register_tools()
        
        logger.info("MCP Server initialized")
    
    async def initialize(self):
        """Initialize server components"""
        await self.session_manager.initialize()
        await self.tools.initialize()
        logger.info("✅ MCP Server components initialized")
    
    def _register_tools(self):
        """Register all available tools"""
        
        # Authentication tools
        self.register_tool(
            name="send_otp",
            function=self.tools.send_otp,
            description="Send OTP to phone number for authentication",
            parameters={
                "phone_number": {"type": "string", "description": "Phone number to send OTP"}
            }
        )
        
        self.register_tool(
            name="verify_otp",
            function=self.tools.verify_otp,
            description="Verify OTP and authenticate user",
            parameters={
                "phone_number": {"type": "string", "description": "Phone number"},
                "otp": {"type": "string", "description": "OTP code to verify"}
            }
        )
        
        # Product search tools
        self.register_tool(
            name="search_products",
            function=self.tools.search_products,
            description="Search for products using natural language",
            parameters={
                "query": {"type": "string", "description": "Search query"},
                "filters": {"type": "object", "description": "Optional filters"},
                "limit": {"type": "integer", "description": "Number of results", "default": 10}
            }
        )
        
        # Cart management tools
        self.register_tool(
            name="add_to_cart",
            function=self.tools.add_to_cart,
            description="Add product to shopping cart",
            parameters={
                "product_id": {"type": "string", "description": "Product ID to add"},
                "quantity": {"type": "integer", "description": "Quantity", "default": 1}
            }
        )
        
        self.register_tool(
            name="view_cart",
            function=self.tools.view_cart,
            description="View current shopping cart contents",
            parameters={}
        )
        
        self.register_tool(
            name="update_cart_item",
            function=self.tools.update_cart_item,
            description="Update quantity of item in cart",
            parameters={
                "product_id": {"type": "string", "description": "Product ID"},
                "quantity": {"type": "integer", "description": "New quantity"}
            }
        )
        
        self.register_tool(
            name="remove_from_cart",
            function=self.tools.remove_from_cart,
            description="Remove item from cart",
            parameters={
                "product_id": {"type": "string", "description": "Product ID to remove"}
            }
        )
        
        # Address management
        self.register_tool(
            name="add_address",
            function=self.tools.add_address,
            description="Add delivery address",
            parameters={
                "name": {"type": "string", "description": "Recipient name"},
                "phone": {"type": "string", "description": "Phone number"},
                "street": {"type": "string", "description": "Street address"},
                "city": {"type": "string", "description": "City"},
                "state": {"type": "string", "description": "State"},
                "postal_code": {"type": "string", "description": "Postal code"},
                "is_default": {"type": "boolean", "description": "Set as default", "default": False}
            }
        )
        
        self.register_tool(
            name="get_addresses",
            function=self.tools.get_addresses,
            description="Get user's saved addresses",
            parameters={}
        )
        
        # Order management
        self.register_tool(
            name="checkout",
            function=self.tools.checkout,
            description="Checkout cart and create order",
            parameters={
                "address_id": {"type": "string", "description": "Delivery address ID"}
            }
        )
        
        self.register_tool(
            name="get_orders",
            function=self.tools.get_orders,
            description="Get user's order history",
            parameters={
                "limit": {"type": "integer", "description": "Number of orders", "default": 10}
            }
        )
        
        self.register_tool(
            name="track_order",
            function=self.tools.track_order,
            description="Track order status",
            parameters={
                "order_id": {"type": "string", "description": "Order ID to track"}
            }
        )
        
        logger.info(f"Registered {len(self._tool_registry)} tools")
    
    def register_tool(self, name: str, function: Callable, description: str, parameters: Dict[str, Any]):
        """Register a tool with the MCP server"""
        self._tool_registry[name] = function
        self._tool_schemas[name] = {
            "name": name,
            "description": description,
            "parameters": parameters
        }
        logger.debug(f"Registered tool: {name}")
    
    def get_available_tools(self) -> List[Dict[str, Any]]:
        """Get list of available tools"""
        return list(self._tool_schemas.values())
    
    async def process_message(self, message: str, session_id: str) -> str:
        """Process user message using Gemini + MCP tools"""
        try:
            # Get or create session
            session = await self.session_manager.get_session(session_id)
            if not session:
                session = await self.session_manager.create_session()
                session_id = session.session_id
            
            # Add user message to history
            await self.session_manager.add_message_to_history(
                session_id, "user", message
            )
            
            # Get conversation context
            history = await self.session_manager.get_conversation_history(session_id, limit=10)
            
            # Create prompt with tool information
            tools_info = self._format_tools_for_prompt()
            
            prompt = f"""
You are an intelligent shopping assistant for an ONDC marketplace. You can help users:
1. Search for products
2. Manage their cart
3. Handle authentication (OTP)
4. Manage delivery addresses
5. Place and track orders

Available tools:
{tools_info}

Conversation history:
{self._format_history_for_prompt(history)}

Current user message: {message}

IMPORTANT INSTRUCTIONS:
- If you need to use a tool, respond with ONLY a raw JSON object (no markdown, no code blocks, no triple backticks)
- The JSON must start with {{ and end with }}
- Format: {{"tool": "tool_name", "arguments": {{"param": "value"}}, "response": "Your complete conversational response"}}
- If no tools are needed, just respond with a friendly, conversational message
- Always be helpful and ask clarifying questions when needed
- When using tools, your "response" field should be a complete, natural conversational message
- Make your responses sound natural and complete, as if you're having a conversation

Example tool usage (send exactly like this, no formatting):
{{"tool": "search_products", "arguments": {{"query": "red shoes", "limit": 10}}, "response": "Great! I'm searching for red shoes for you. Let me see what's available..."}}

Example normal response:
Hello! I'd be happy to help you find products. What are you looking for today?
"""
            
            # Get response from Gemini
            response = await self._get_gemini_response(prompt)
            
            # Check if response contains tool usage
            tool_result = await self._handle_tool_usage(response, session_id)
            
            if tool_result:
                final_response = tool_result
            else:
                final_response = response
            
            # Add assistant response to history
            await self.session_manager.add_message_to_history(
                session_id, "assistant", final_response
            )
            
            return final_response
            
        except Exception as e:
            logger.error(f"Error processing message: {e}")
            return f"I apologize, but I encountered an error: {str(e)}. Please try again."
    
    async def _get_gemini_response(self, prompt: str) -> str:
        """Get response from Gemini"""
        try:
            response = await asyncio.to_thread(
                self.model.generate_content, prompt
            )
            return response.text
        except Exception as e:
            logger.error(f"Gemini API error: {e}")
            logger.error(f"Error type: {type(e).__name__}")
            logger.error(f"Error details: {str(e)}")
            return f"I'm having trouble processing your request right now. Error: {str(e)[:100]}"
    
    async def _handle_tool_usage(self, response: str, session_id: str) -> Optional[str]:
        """Handle tool usage if response contains tool call"""
        try:
            # Log the raw response for debugging
            logger.debug(f"Raw Gemini response: {response[:200]}...")
            
            # Extract JSON from markdown code blocks if present
            json_str = response.strip()
            
            # Check for markdown code blocks
            if "```json" in json_str:
                json_start = json_str.find("```json") + 7
                json_end = json_str.find("```", json_start)
                if json_end > json_start:
                    json_str = json_str[json_start:json_end].strip()
                    logger.debug(f"Extracted JSON from markdown: {json_str[:100]}...")
            elif "```" in json_str:
                # Handle generic code block
                json_start = json_str.find("```") + 3
                json_end = json_str.find("```", json_start)
                if json_end > json_start:
                    json_str = json_str[json_start:json_end].strip()
            
            # Try to parse as JSON
            if json_str.startswith('{'):
                tool_data = json.loads(json_str)
                
                if "tool" in tool_data and "arguments" in tool_data:
                    tool_name = tool_data["tool"]
                    arguments = tool_data["arguments"]
                    
                    logger.info(f"Executing tool: {tool_name} with args: {arguments}")
                    
                    # Execute tool
                    result = await self.execute_tool(tool_name, arguments, session_id)
                    
                    # Return combined response
                    user_response = tool_data.get("response", "")
                    if result.success:
                        tool_result = self._format_tool_result(result.result)
                        
                        # Combine responses into a single cohesive message
                        if user_response and tool_result:
                            # If tool result is just a status message, integrate it better
                            if tool_result == "No products found matching your criteria.":
                                return f"{user_response} Unfortunately, I couldn't find any products matching your search. Try different keywords or browse our categories!"
                            elif tool_result == "Your cart is empty.":
                                return f"{user_response} Your cart is currently empty. Would you like to browse some products?"
                            else:
                                # For detailed results, combine them naturally
                                return f"{user_response}\n\n{tool_result}"
                        elif user_response:
                            return user_response
                        else:
                            return tool_result
                    else:
                        return f"Sorry, I couldn't complete that action: {result.error}"
            
            return None
            
        except json.JSONDecodeError as e:
            logger.warning(f"Failed to parse JSON from response: {e}")
            logger.debug(f"Response that failed parsing: {json_str[:200]}...")
            return None
        except Exception as e:
            logger.error(f"Error handling tool usage: {e}")
            return None
    
    def _format_tools_for_prompt(self) -> str:
        """Format tools information for prompt"""
        tools_text = []
        for tool_name, schema in self._tool_schemas.items():
            params = ", ".join([f"{k}: {v.get('description', v.get('type', ''))}" 
                              for k, v in schema["parameters"].items()])
            tools_text.append(f"- {tool_name}({params}): {schema['description']}")
        
        return "\n".join(tools_text)
    
    def _format_history_for_prompt(self, history: List[Dict]) -> str:
        """Format conversation history for prompt"""
        if not history:
            return "No previous conversation"
        
        formatted = []
        for msg in history[-5:]:  # Last 5 messages
            role = msg["role"]
            content = msg["content"]
            formatted.append(f"{role}: {content}")
        
        return "\n".join(formatted)
    
    def _format_tool_result(self, result: Any) -> str:
        """Format tool result for user display"""
        if isinstance(result, dict):
            if "products" in result:
                # Format product search results
                products = result["products"]
                if not products:
                    return "No products found matching your criteria."
                
                formatted = "Here are the products I found:\n\n"
                for i, product in enumerate(products[:5], 1):
                    formatted += f"{i}. **{product['name']}**\n"
                    formatted += f"   Price: ₹{product['price']}\n"
                    formatted += f"   Brand: {product.get('brand', 'N/A')}\n"
                    if product.get('description'):
                        formatted += f"   {product['description'][:100]}...\n"
                    formatted += f"   Product ID: {product['id']}\n\n"
                
                return formatted
            
            elif "items" in result:
                # Format cart contents
                items = result["items"]
                if not items:
                    return "Your cart is empty."
                
                formatted = "Your cart contents:\n\n"
                total = 0
                for item in items:
                    subtotal = item["quantity"] * item["price"]
                    formatted += f"• {item['product_name']} x{item['quantity']} = ₹{subtotal}\n"
                    total += subtotal
                
                formatted += f"\n**Total: ₹{total}**"
                return formatted
            
            elif "orders" in result:
                # Format orders
                orders = result["orders"]
                if not orders:
                    return "You have no orders yet."
                
                formatted = "Your recent orders:\n\n"
                for order in orders:
                    formatted += f"Order #{order['id'][:8]}\n"
                    formatted += f"Status: {order['status'].title()}\n"
                    formatted += f"Amount: ₹{order['total_amount']}\n"
                    formatted += f"Date: {order['created_at'][:10]}\n\n"
                
                return formatted
        
        # Default formatting
        return str(result)
    
    async def execute_tool(self, tool_name: str, arguments: Dict[str, Any], session_id: str) -> MCPResponse:
        """Execute a specific tool"""
        try:
            if tool_name not in self._tool_registry:
                return MCPResponse(
                    success=False,
                    error=f"Tool '{tool_name}' not found",
                    session_id=session_id
                )
            
            # Add session_id to arguments
            arguments["session_id"] = session_id
            
            # Execute tool
            tool_function = self._tool_registry[tool_name]
            result = await tool_function(**arguments)
            
            return MCPResponse(
                success=True,
                result=result,
                session_id=session_id
            )
            
        except Exception as e:
            logger.error(f"Error executing tool {tool_name}: {e}")
            return MCPResponse(
                success=False,
                error=str(e),
                session_id=session_id
            )
    
    async def close(self):
        """Close server and cleanup resources"""
        await self.session_manager.close()
        await self.tools.close()
        logger.info("MCP Server closed")