import logging
from django.utils import timezone
from .models import BankConnection, BankTransaction

logger = logging.getLogger(__name__)

class BankingService:
    """
    Handles interactions with Open Banking providers.
    Currently uses a mock structure. Replace HTTP calls with real provider SDKs (e.g., Okra/Mono) in production.
    """

    @staticmethod
    def initiate_connection(user, farm, provider):
        """
        Step 1: Generate a mock provider connection ID and return a mock auth URL.
        In production, this calls the provider's /connect endpoint.
        """
        # Mocking the provider response
        mock_provider_id = f"conn_{provider}_{user.id}_{int(timezone.now().timestamp())}"
        mock_auth_url = f"https://{provider}.com/auth?token={mock_provider_id}"
        
        connection = BankConnection.objects.create(
            user=user,
            farm=farm,
            provider=provider,
            provider_connection_id=mock_provider_id,
            bank_name="Mock Bank (Pending)",
            masked_account_number="****0000",
            consent_status=BankConnection.ConsentStatus.PENDING
        )
        return connection, mock_auth_url

    @staticmethod
    def handle_callback(provider_connection_id, status, account_details):
        """
        Step 2: Handle the provider's callback after user authorizes.
        Updates the connection status and stores masked account info.
        """
        try:
            connection = BankConnection.objects.get(provider_connection_id=provider_connection_id)
            connection.consent_status = BankConnection.ConsentStatus.ACTIVE
            connection.bank_name = account_details.get('bank_name', 'Unknown Bank')
            connection.masked_account_number = account_details.get('masked_account', '****')
            connection.account_name = account_details.get('account_name', '')
            connection.access_token = account_details.get('access_token', '') # Must be encrypted in prod
            connection.save()
            return connection
        except BankConnection.DoesNotExist:
            logger.error(f"Callback received for unknown connection: {provider_connection_id}")
            return None

    @staticmethod
    def sync_transactions(connection):
        """
        Step 3: Fetch and store transactions. 
        Uses bulk_create with ignore_conflicts for safe, duplicate-free imports.
        """
        if connection.consent_status != BankConnection.ConsentStatus.ACTIVE:
            raise ValueError("Cannot sync transactions for an inactive connection.")

        # Mocking transaction data from provider
        mock_transactions = [
            {
                'id': f"txn_{connection.id}_1",
                'date': timezone.now().date(),
                'amount': 50000.00,
                'currency': 'NGN',
                'description': 'Feed Purchase Payment',
                'reference': 'REF123',
                'direction': 'DEBIT',
                'raw': {'mock': True}
            },
            {
                'id': f"txn_{connection.id}_2",
                'date': timezone.now().date(),
                'amount': 150000.00,
                'currency': 'NGN',
                'description': 'Egg Sales Deposit',
                'reference': 'REF456',
                'direction': 'CREDIT',
                'raw': {'mock': True}
            }
        ]

        txns_to_create = []
        for txn in mock_transactions:
            txns_to_create.append(BankTransaction(
                connection=connection,
                provider_transaction_id=txn['id'],
                date=txn['date'],
                amount=txn['amount'],
                currency=txn['currency'],
                description=txn['description'],
                reference=txn['reference'],
                direction=txn['direction'],
                raw_data=txn['raw']
            ))

        # bulk_create with ignore_conflicts handles the unique_together constraint safely
        BankTransaction.objects.bulk_create(txns_to_create, ignore_conflicts=True)
        return len(txns_to_create)