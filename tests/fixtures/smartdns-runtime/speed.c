/* Exercise the pinned core's real callback without sending packets. */
#include <arpa/inet.h>
#include <assert.h>
#include <errno.h>
#include <string.h>
#include <sys/time.h>

enum { DNS_T_A = 1, DNS_T_AAAA = 28, DNS_T_HTTPS = 65, DNS_MAX_CNAME_LEN = 256,
       DNS_RR_AAAA_LEN = 16, DNS_RESPONSE_MODE_FIRST_PING_IP = 1 };
typedef enum { PING_RESULT_RESPONSE, PING_RESULT_END, PING_RESULT_TIMEOUT, PING_RESULT_ERROR } FAST_PING_RESULT;
typedef int dns_type_t;
struct hlist_node { void *unused; };
struct ping_host_struct;
struct dns_request {
    int ping_time, ip_addr_type, has_cname, has_ip, qtype, dualstack_selection, has_soa;
    int has_ping_result, send_tick, response_mode;
    unsigned char ip_addr[16];
    char cname[DNS_MAX_CNAME_LEN];
};
static int is_ipv6_ready;
static struct dns_ip_address *_dns_ip_address_get(struct dns_request *, unsigned char *, dns_type_t);
#define tlog(...) ((void)0)
#define get_tick_count() 0
#define is_private_addr_sockaddr(...) 0
#define safe_strncpy(dst, src, n) strncpy(dst, src, n)
#define fast_ping_stop(...) assert(0)
#define _dns_server_request_release(...) assert(0)
#define _dns_server_request_complete(...) assert(0)
#include "ping.h"

static struct dns_ip_address record;
static struct dns_ip_address *_dns_ip_address_get(struct dns_request *request, unsigned char *ip, dns_type_t type)
{
    assert(type == request->qtype);
    return &record;
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    struct sockaddr_storage addr = {0};
    struct sockaddr_in6 *v6 = (struct sockaddr_in6 *)&addr;
    struct dns_request request = {.ping_time = -1, .qtype = DNS_T_A};
    if (inet_pton(AF_INET6, argv[1], &v6->sin6_addr) == 1) {
        v6->sin6_family = AF_INET6;
        if (!IN6_IS_ADDR_V4MAPPED(&v6->sin6_addr)) request.qtype = DNS_T_AAAA;
    } else {
        struct sockaddr_in *v4 = (struct sockaddr_in *)&addr;
        v4->sin_family = AF_INET;
        assert(inet_pton(AF_INET, argv[1], &v4->sin_addr) == 1);
    }
    /* A cache estimate must not beat the first real measurement. */
    record.ping_time = 1;
    int delays[] = {700, 200, 750};
    for (int i = 0; i < 3; i++) {
        struct timeval tv = {.tv_usec = delays[i] * 1000};
        _dns_server_ping_result(NULL, argv[1], PING_RESULT_RESPONSE, (struct sockaddr *)&addr,
                                sizeof(addr), i, 60, &tv, 0, &request);
        assert(request.ping_time == (i == 0 ? 7000 : 2000));
        if (i < 2) assert(record.ping_time == request.ping_time);
    }
    if (record.ping_time == 7500) return 1; /* original late, slower probe */
    assert(record.ping_time == 2000);
    return 0;
}
