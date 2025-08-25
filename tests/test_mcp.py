"""Test MCP Server functionality"""

import asyncio
import json
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mcp_server.server import MCPServer


async def test_mcp_server():
    """Test basic MCP server functionality"""
    print("🧪 Testing MCP Server...")
    
    try:
        # Initialize server
        print("1. Initializing MCP Server...")
        mcp_server = MCPServer()
        await mcp_server.initialize()
        print("   ✅ MCP Server initialized")
        
        # Test session creation
        print("\n2. Testing session management...")
        session = await mcp_server.session_manager.create_session("9876543210")
        print(f"   ✅ Session created: {session.session_id}")
        
        # Test available tools
        print("\n3. Testing tool registry...")
        tools = mcp_server.get_available_tools()
        print(f"   ✅ Found {len(tools)} tools:")
        for tool in tools:
            print(f"      - {tool['name']}: {tool['description']}")
        
        # Test basic search
        print("\n4. Testing product search...")
        response = await mcp_server.process_message("Show me red shirts", session.session_id)
        print(f"   ✅ Search response: {response[:100]}...")
        
        # Test authentication flow
        print("\n5. Testing authentication...")
        otp_response = await mcp_server.process_message("I want to login with 9876543210", session.session_id)
        print(f"   ✅ OTP response: {otp_response[:100]}...")
        
        # Test cart operations
        print("\n6. Testing cart operations...")
        cart_response = await mcp_server.process_message("Show my cart", session.session_id)
        print(f"   ✅ Cart response: {cart_response[:100]}...")
        
        # Test conversation history
        print("\n7. Testing conversation history...")
        history = await mcp_server.session_manager.get_conversation_history(session.session_id)
        print(f"   ✅ Found {len(history)} messages in history")
        
        # Cleanup
        await mcp_server.close()
        print("\n✅ All tests passed! MCP Server is working correctly.")
        
        return True
        
    except Exception as e:
        print(f"\n❌ Test failed with error: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_catalog_service():
    """Test catalog service separately"""
    print("\n🔍 Testing Catalog Service...")
    
    try:
        from services.catalog_service import CatalogService
        
        catalog_service = CatalogService()
        await catalog_service.initialize()
        
        # Test search
        results = await catalog_service.search_products("red shirt")
        print(f"   ✅ Found {len(results.products)} products for 'red shirt'")
        
        if results.products:
            product = results.products[0]
            print(f"      First result: {product.name} - ₹{product.price}")
        
        # Test stats
        stats = await catalog_service.get_stats()
        print(f"   ✅ Catalog stats: {stats}")
        
        await catalog_service.close()
        return True
        
    except Exception as e:
        print(f"   ❌ Catalog test failed: {e}")
        return False


async def test_vector_search():
    """Test vector search functionality"""
    print("\n🔮 Testing Vector Search...")
    
    try:
        from vector_store.search import VectorSearch
        
        vector_search = VectorSearch()
        await vector_search.initialize()
        
        # Test search
        results = await vector_search.search("running shoes", limit=3)
        print(f"   ✅ Vector search found {len(results)} results")
        
        for result in results:
            print(f"      - {result.get('name', 'Unknown')} (score: {result.get('similarity_score', 0):.3f})")
        
        # Test stats
        stats = await vector_search.get_collection_stats()
        print(f"   ✅ Vector DB stats: {stats}")
        
        await vector_search.close()
        return True
        
    except Exception as e:
        print(f"   ❌ Vector search test failed: {e}")
        return False


async def run_all_tests():
    """Run all tests"""
    print("🚀 Starting ONDC MCP Server Tests\n")
    
    tests = [
        ("MCP Server", test_mcp_server),
        ("Catalog Service", test_catalog_service),
        ("Vector Search", test_vector_search)
    ]
    
    results = []
    for test_name, test_func in tests:
        try:
            result = await test_func()
            results.append((test_name, result))
        except Exception as e:
            print(f"❌ {test_name} test crashed: {e}")
            results.append((test_name, False))
    
    # Summary
    print("\n" + "="*50)
    print("📊 TEST RESULTS SUMMARY")
    print("="*50)
    
    passed = 0
    for test_name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{status} - {test_name}")
        if result:
            passed += 1
    
    print(f"\nTotal: {passed}/{len(results)} tests passed")
    
    if passed == len(results):
        print("\n🎉 All tests passed! Your MCP server is ready to use.")
        print("\nTo start the server, run:")
        print("  python main.py")
        print("\nTo test the API, visit:")
        print("  http://localhost:8000/docs")
    else:
        print("\n⚠️  Some tests failed. Please check the errors above.")


if __name__ == "__main__":
    asyncio.run(run_all_tests())