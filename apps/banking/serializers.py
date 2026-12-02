from rest_framework import serializers
from .models import BankConnection, BankTransaction


class BankConnectionSerializer(serializers.ModelSerializer):
    class Meta:
        model = BankConnection
        fields = [
            'id', 'user', 'farm', 'provider', 'provider_connection_id', 
            'bank_name', 'masked_account_number', 'account_name', 
            'consent_status', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'user', 'farm', 'provider_connection_id', 'consent_status', 'created_at', 'updated_at']


class BankTransactionSerializer(serializers.ModelSerializer):
    bank_name = serializers.CharField(source='connection.bank_name', read_only=True)
    masked_account = serializers.CharField(source='connection.masked_account_number', read_only=True)

    class Meta:
        model = BankTransaction
        fields = [
            'id', 'connection', 'bank_name', 'masked_account', 
            'provider_transaction_id', 'date', 'amount', 'currency', 
            'description', 'reference', 'direction', 'created_at'
        ]
        read_only_fields = ['id', 'connection', 'created_at']