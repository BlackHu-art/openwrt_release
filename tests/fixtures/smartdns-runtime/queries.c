/* Runtime contracts for the verified SmartDNS archive. 1 = reproduced bug.
 * Use the real packet codec and two production functions. Model the server
 * and the plugin registry without sockets, filesystem writes or shared objects.
 */
#include "smartdns/dns.h"
#include "smartdns/tlog.h"
#include "smartdns/lib/stringutil.h"
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

int tlog_ext(tlog_level level, const char *file, int line, const char *func,
             void *userptr, const char *format, ...) { return 0; }

struct dns_conf_group {
    struct {
        struct { int ipv4_enable, ipv6_enable; } ipset_no_speed;
        struct { int ip_enable, ip6_enable; } nftset_no_speed;
    } ipset_nftset;
    struct { int prefix_len; } dns_dns64;
};
struct dns_request {
    struct dns_conf_group *conf;
    int request_wait, ip_map_num, is_mdns_lookup, rcode, force_soa, ip_ttl;
    int dualstack_selection_query, dualstack_selection_has_ip;
    int dualstack_selection_ping_time, has_ping_result, complete, released;
};
#define DNS_SERVER_ADDR_TTL 60
#define _dns_server_get_conf_ttl(request, ttl) (ttl)
#define _dns_server_request_release(request) ((request)->released++)
#define _dns_server_request_complete(request) ((request)->complete++)
#define pthread_mutex_lock(lock) ((void)0)
#define pthread_mutex_unlock(lock) ((void)0)
#define atomic_read(ptr) (*(ptr))

#define DNS_MAX_PATH 256
struct dns_conf_plugin { char file[DNS_MAX_PATH], args[256]; int argc, args_len; };
static struct dns_conf_plugin *registered;
#define conf_get_conf_fullpath(src, dst, len) safe_strncpy(dst, src, len)
#define access(file, mode) strcmp(file, "/test.so")
#define _config_get_plugin(file) registered
#define zalloc(n, size) calloc(n, size)
#define hash_string(file) 1
#define hash_add(table, node, key) do { assert(!registered); registered = plugin; } while (0)

#include "functions.h"

static int compression(void)
{
    /* Upstream deb4840d. These names have the same dictionary hash. */
    const char *owner = "an.example.com", *alias = "c0.example.com";
    unsigned char addr[4] = {1, 2, 3, 4}, data[DNS_PACKSIZE], wire[DNS_PACKSIZE];
    struct dns_packet *packet = (struct dns_packet *)data;
    struct dns_head head = {0};
    assert(dns_packet_init(packet, sizeof(data), &head) == 0);
    assert(dns_add_domain(packet, owner, DNS_T_A, DNS_C_IN) == 0);
    assert(dns_add_CNAME(packet, DNS_RRS_AN, owner, 300, alias) == 0);
    assert(dns_add_A(packet, DNS_RRS_AN, alias, 300, addr) == 0);
    int len = dns_encode(wire, sizeof(wire), packet);
    assert(len > 0 && dns_decode(packet, sizeof(data), wire, len) == 0);
    int count, ttl;
    char name[DNS_MAX_CNAME_LEN], target[DNS_MAX_CNAME_LEN];
    struct dns_rrs *rrs = dns_get_rrs_start(packet, DNS_RRS_AN, &count);
    assert(rrs && count == 2 && dns_get_CNAME(rrs, name, sizeof(name), &ttl, target, sizeof(target)) == 0);
    assert(!strcmp(name, owner));
    if (!strcmp(target, owner)) return 1;
    assert(!strcmp(target, alias));
    rrs = dns_get_rrs_next(packet, rrs);
    assert(rrs && dns_get_A(rrs, name, sizeof(name), &ttl, addr) == 0);
    assert(!strcmp(name, alias) && len == 65); /* Genuine repeats still compressed. */
    return 0;
}

static int mdns(void)
{
    struct dns_conf_group conf = {0};
    struct dns_request request = {
        .conf = &conf, .request_wait = 2, .is_mdns_lookup = 1, .rcode = DNS_RC_SERVFAIL
    };
    _dns_server_query_end(&request);
    assert(request.request_wait == 1 && request.released == 1 && !request.complete);
    if (request.force_soa) return 1;
    assert(request.rcode == DNS_RC_SERVFAIL && !request.ip_ttl);
    struct dns_request timeout = request;
    request.rcode = DNS_RC_NOERROR;
    request.ip_map_num = 1;
    _dns_server_query_end(&request);
    assert(request.complete && !request.force_soa && request.released == 2);
    _dns_server_query_end(&timeout);
    assert(timeout.complete && timeout.force_soa && timeout.rcode == DNS_RC_NOERROR);
    return 0;
}

static int duplicate_plugin(void)
{
    char *args[] = {"plugin", "/test.so", "first"};
    assert(_config_plugin(NULL, 3, args) == 0 && registered);
    args[2] = "second";
    int result = _config_plugin(NULL, 3, args);
    assert(registered->argc == 2 && !strcmp(registered->args + sizeof("/test.so"), "first"));
    args[1] = "/missing.so";
    assert(_config_plugin(NULL, 3, args) == -1);
    free(registered);
    return result != 0;
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    if (!strcmp(argv[1], "compression")) return compression();
    if (!strcmp(argv[1], "mdns")) return mdns();
    if (!strcmp(argv[1], "plugin")) return duplicate_plugin();
    return 2;
}
