SELECT table, formatReadableSize(sum(bytes_on_disk)) AS size
FROM system.parts
WHERE active=1 AND database='neot'
GROUP BY table
ORDER BY sum(bytes_on_disk) DESC;
