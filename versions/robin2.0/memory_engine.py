from config import MEMORY_CONFIG, USER_ID, MEM_COLLECTION

# Lazy initialization
mem_client = None

def get_mem_client():
    """Get or initialize Mem0 client lazily."""
    global mem_client
    if mem_client is not None:
        return mem_client
    
    try:
        from mem0 import Memory
        config = MEMORY_CONFIG.copy()
        if "vector_store" in config:
            config["vector_store"]["config"]["collection_name"] = MEM_COLLECTION
        
        mem_client = Memory.from_config(config)
        print(f"✅ Mem0 Client initialized")
    except Exception as e:
        print(f"❌ Mem0 Init Failed: {e}")
        mem_client = None
    
    return mem_client

def search_memory(query, user_id=USER_ID):
    client = get_mem_client()
    if not client: 
        return []
    try:
        search_results = client.search(query=query, user_id=user_id)
        if isinstance(search_results, dict):
            results = search_results.get("results", [])
        else:
            results = search_results
        return [res.get('memory') for res in results if isinstance(res, dict) and 'memory' in res]
    except Exception as e:
        print(f"⚠️ Memory Search Error: {e}")
        return []

def add_to_memory(user_input, ai_response):
    """Hand over conversation to Mem0 to extract facts into robin_memories.
    
    NOTE: This runs in a background thread and should never block or print errors.
    """
    client = get_mem_client()
    if not client:
        return

    # 1. VALIDATION: Prevent saving errors or empty turns
    if not ai_response or any(err in str(ai_response) for err in ["429", "RESOURCE_EXHAUSTED"]):
        return

    try:
        # 2. CONSTRUCT INTERACTION
        interaction = f"User: {user_input} | Assistant: {ai_response}"
        
        # 3. ADD TO MEMORY
        # Running in background thread - errors should never block or print
        try:
            client.add(interaction, user_id=USER_ID)
            # Silent on success - no user-facing output
        except TypeError as te:
            # Handle Mem0 API constraints silently
            # (e.g., "group argument must be None")
            pass
        
    except Exception:
        # Completely silent - running in background thread
        # Memory saves are nice-to-have, not critical
        pass