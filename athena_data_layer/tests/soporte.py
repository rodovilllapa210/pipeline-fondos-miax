"""Dobles de catálogo y bloqueo de accesos AWS/red para las pruebas unittest."""

import copy
import socket
import unittest
from unittest.mock import patch

import boto3
from botocore.client import BaseClient
from botocore.exceptions import ClientError
from catalogo import PARTICIONES, descriptor


def error_aws(codigo, operacion):
    return ClientError({"Error": {"Code": codigo, "Message": "Error simulado"}}, operacion)


class SinAWS(unittest.TestCase):
    def setUp(self):
        super().setUp()
        def prohibido(*args, **kwargs):
            raise AssertionError("Acceso externo sin simular: prueba abortada")
        for objeto, atributo in ((boto3, 'client'), (boto3.session.Session, 'client'),
                                 (BaseClient, '_make_api_call'), (socket, 'getaddrinfo'),
                                 (socket.socket, 'connect'), (socket.socket, 'connect_ex')):
            parche = patch.object(objeto, atributo, side_effect=prohibido)
            parche.start()
            self.addCleanup(parche.stop)


class GlueSimulado:
    def __init__(self, bucket='origen'):
        self.tabla = {'TableType': 'EXTERNAL_TABLE', 'PartitionKeys': copy.deepcopy(PARTICIONES),
                      'StorageDescriptor': descriptor(f's3://{bucket}/curated/fondos/')}
        self.particiones = {}
        self.creadas = 0
        self.fallo = None

    def get_table(self, **kwargs):
        return {'Table': copy.deepcopy(self.tabla)}

    def get_partition(self, PartitionValues, **kwargs):
        clave = tuple(PartitionValues)
        if clave not in self.particiones:
            raise error_aws('EntityNotFoundException', 'GetPartition')
        return {'Partition': copy.deepcopy(self.particiones[clave])}

    def create_partition(self, PartitionInput, **kwargs):
        if self.fallo:
            raise self.fallo
        clave = tuple(PartitionInput['Values'])
        if clave in self.particiones:
            raise error_aws('AlreadyExistsException', 'CreatePartition')
        self.particiones[clave] = copy.deepcopy(PartitionInput)
        self.creadas += 1
        return {}
