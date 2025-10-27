from django.shortcuts import get_object_or_404
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from .models import Country
from .serializers import CountrySerializer
import requests
import random
from django.utils import timezone
from django.db.models import Q
from decimal import Decimal

class CountryViewSet(viewsets.ModelViewSet):
    queryset = Country.objects.all()
    serializer_class = CountrySerializer
    lookup_field = 'name'

    def get_queryset(self):
        queryset = Country.objects.all()
        region = self.request.query_params.get('region', None)
        currency = self.request.query_params.get('currency', None)
        sort = self.request.query_params.get('sort', None)

        if region:
            queryset = queryset.filter(region__iexact=region)
        if currency:
            queryset = queryset.filter(currency_code__iexact=currency)
        if sort:
            if sort == 'gdp_desc':
                queryset = queryset.order_by('-estimated_gdp')
            elif sort == 'gdp_asc':
                queryset = queryset.order_by('estimated_gdp')

        return queryset


    @action(detail=False, methods=['post'])
    def refresh(self, request):
        try:
            # Fetch countries
            countries_response = requests.get(
                'https://restcountries.com/v2/all?fields=name,capital,region,population,flag,currencies',
                timeout=10
            )
            if countries_response.status_code != 200:
                return Response(
                    {"error": "External data source unavailable", 
                     "details": "Could not fetch data from REST Countries API"},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE
                )

            # Fetch exchange rates
            rates_response = requests.get('https://open.er-api.com/v6/latest/USD', timeout=10)
            if rates_response.status_code != 200:
                return Response(
                    {"error": "External data source unavailable", 
                     "details": "Could not fetch data from Exchange Rates API"},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE
                )

            exchange_rates = rates_response.json()['rates']
            
            # Process each country
            for country_data in countries_response.json():
                try:
                    currency_code = None
                    exchange_rate = None
                    estimated_gdp = 0

                    if 'currencies' in country_data and country_data['currencies']:
                        currency_code = country_data['currencies'][0]['code']
                        exchange_rate = exchange_rates.get(currency_code)
                        
                        if exchange_rate and country_data['population']:
                            gdp_multiplier = random.uniform(1000, 2000)
                            estimated_gdp = (country_data['population'] * gdp_multiplier) / exchange_rate

                    # Update or create country record
                    Country.objects.update_or_create(
                        name=country_data['name'],
                        defaults={
                            'capital': country_data.get('capital'),
                            'region': country_data.get('region'),
                            'population': country_data.get('population', 0),
                            'currency_code': currency_code,
                            'exchange_rate': exchange_rate,
                            'estimated_gdp': estimated_gdp,
                            'flag_url': country_data.get('flag'),
                            'last_refreshed_at': timezone.now()
                        }
                    )

                except Exception as e:
                    print(f"Error processing country {country_data.get('name')}: {str(e)}")
                    continue

            return Response({'status': 'Data refreshed successfully'})

        except Exception as e:
            return Response(
                {"error": "Internal server error", "details": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
    
    def retrieve(self, request, name=None):
        """
        GET /countries/:name  (case-insensitive)
        Returns 404 JSON if not found.
        """
        lookup = name or self.kwargs.get('name')
        try:
            country = Country.objects.get(name__iexact=lookup)
        except Country.DoesNotExist:
            return Response({"error": "Country not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = self.get_serializer(country)
        return Response(serializer.data)
    
    def destroy(self, request, name=None):
        """
        DELETE /countries/:name  (case-insensitive)
        Returns 404 JSON if not found. On success returns 204 No Content.
        """
        lookup = name or self.kwargs.get('name')
        try:
            country = Country.objects.get(name__iexact=lookup)
        except Country.DoesNotExist:
            return Response({"error": "Country not found"}, status=status.HTTP_404_NOT_FOUND)
        country.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


    @action(detail=False, methods=['get'])
    def status(self, request):
        total_countries = Country.objects.count()
        last_refresh = Country.objects.order_by('-last_refreshed_at').first()
        
        return Response({
            'total_countries': total_countries,
            'last_refreshed_at': last_refresh.last_refreshed_at if last_refresh else None
        })