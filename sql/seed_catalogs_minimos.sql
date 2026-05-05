INSERT INTO tipos_proceso (codigo, nombre)
VALUES
  ('HALLAZGO', 'Hallazgos'),
  ('INDAGACION_PRELIMINAR', 'Indagaciones Preliminares'),
  ('PRF_ORDINARIO', 'PRF Ordinario'),
  ('PRF_VERBAL', 'PRF Verbal'),
  ('COBRO_COACTIVO', 'Cobro Coactivo'),
  ('PASF', 'PASF')
ON DUPLICATE KEY UPDATE nombre = VALUES(nombre);

INSERT INTO estados_proceso (codigo, nombre)
VALUES
  ('ACTIVO', 'Activo'),
  ('EN_TRAMITE', 'En trámite'),
  ('ARCHIVADO', 'Archivado'),
  ('TERMINADO', 'Terminado')
ON DUPLICATE KEY UPDATE nombre = VALUES(nombre);
