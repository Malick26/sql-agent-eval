def test_package_imports():
    import sql_agent_eval

    assert callable(sql_agent_eval.main)
