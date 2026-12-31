from pathlib import Path

with open(Path(__file__).resolve().parent / "tests" / "wallet" / "test_ledger_concurrency.py", 'r') as f:
    content = f.read()

# Fix 1: Import AccountType and AccountStatus
content = content.replace(
    'from app.wallet.models.ledger import AccountModel, LedgerEntryModel, EntryType, AccountOwnerType',
    'from app.wallet.models.ledger import AccountModel, LedgerEntryModel, EntryType, AccountOwnerType, AccountType, AccountStatus'
)

# Fix 2: Fix funded_account fixture
content = content.replace(
    '''@ pytest.fixture
def funded_account(app, test_user):
    """Create a funded account for testing."""
    account = AccountRepository().get_or_create(test_user.id, AccountOwnerType.USER, 'USD')''',
    '''@ pytest.fixture
def funded_account(app, test_user):
    """Create a funded account for testing."""
    from app.wallet.routes import get_or_create_account
    account = get_or_create_account(test_user.id, 'USD')''')

# Fix 3: Fix test_user_wallet_ownership
content = content.replace(
    '''    def test_user_wallet_ownership(self, app, test_user):
        """Test that a user can own a wallet."""
        account = AccountRepository().get_or_create(test_user.id, AccountOwnerType.USER, 'USD')''',
    '''    def test_user_wallet_ownership(self, app, test_user):
        """Test that a user can own a wallet."""
        from app.wallet.routes import get_or_create_account
        account = get_or_create_account(test_user.id, 'USD')''')

# Fix 4: Fix test_organisation_wallet_ownership - unique legal name
content = content.replace(
    '''    def test_organisation_wallet_ownership(self, app):
        """Test that an organisation can own a wallet."""
        from app.identity.models.organisation import Organisation
        
        org = Organisation(
            org_id=str(uuid4()),
            legal_name="Test Organisation",''',
    '''    def test_organisation_wallet_ownership(self, app):
        """Test that an organisation can own a wallet."""
        from app.identity.models.organisation import Organisation
        
        org = Organisation(
            org_id=str(uuid4()),
            legal_name="Test Organisation " + str(uuid4()),''')

# Fix 5: Fix test_user_and_org_wallets_separate - unique legal name
content = content.replace(
    '''    def test_user_and_org_wallets_separate(self, app, test_user):
        """Test that user wallet and org wallet are separate."""
        from app.identity.models.organisation import Organisation
        
        org = Organisation(
            org_id=str(uuid4()),
            legal_name="Test Org",''',
    '''    def test_user_and_org_wallets_separate(self, app, test_user):
        """Test that user wallet and org wallet are separate."""
        from app.identity.models.organisation import Organisation
        
        org = Organisation(
            org_id=str(uuid4()),
            legal_name="Test Org " + str(uuid4()),''')

with open(Path(__file__).resolve().parent / "tests" / "wallet" / "test_ledger_concurrency.py", 'w') as f:
    f.write(content)

print('All fixes applied')