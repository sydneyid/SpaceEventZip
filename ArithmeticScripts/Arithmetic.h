#pragma once
#ifndef ARITHMETIC_H
#define ARITHMETIC_H

#include "../EventScripts/EventManager.h"
#include "../IndexScripts/Index.h"

///#include <bits/stdc++.h>

// Find the max attribute of an id event (can receive id or index get functions returning int)
int findMaxAttribute(queue<IdEvent>* id_events_queue, unsigned long long queue_size, int (IdEvent::* get_function_pointer)())
{
    if((*id_events_queue).empty() || queue_size == 0) return 0;
    IdEvent current_id_event = (*id_events_queue).front();
    int max_val = (current_id_event.*get_function_pointer)();
    unsigned long long queue_counter = 0;
    while (queue_counter<queue_size) {
        current_id_event = (*id_events_queue).front();
        int v = (current_id_event.*get_function_pointer)();
        if (v>max_val) max_val = v;
        (*id_events_queue).pop();
        (*id_events_queue).push(current_id_event);
        queue_counter++;
    }
    return max_val;
}

// Overload for IdEvent getters returning long long (e.g. getTimestamp)
long long findMaxAttribute(queue<IdEvent>* id_events_queue, unsigned long long queue_size, long long (IdEvent::* get_function_pointer)())
{
    if((*id_events_queue).empty() || queue_size == 0) return 0;
    IdEvent current_id_event = (*id_events_queue).front();
    long long max_val = (current_id_event.*get_function_pointer)();
    unsigned long long queue_counter = 0;
    while (queue_counter<queue_size) {
        current_id_event = (*id_events_queue).front();
        long long v = (current_id_event.*get_function_pointer)();
        if (v>max_val) max_val = v;
        (*id_events_queue).pop();
        (*id_events_queue).push(current_id_event);
        queue_counter++;
    }
    return max_val;
}

// Find the max attribute of an index event (int getter, e.g. getNumberOfElements)
int findMaxAttribute(queue<Index>* id_events_queue, int (Index::* get_function_pointer)())
{
    if((*id_events_queue).empty()) return 0;
    Index current_id_event = (*id_events_queue).front();
    int max_val = (current_id_event.*get_function_pointer)();
    unsigned long long queue_size = (*id_events_queue).size();
    unsigned long long queue_counter = 0;
    while (queue_counter<queue_size) {
        current_id_event = (*id_events_queue).front();
        int v = (current_id_event.*get_function_pointer)();
        if (v>max_val) max_val = v;
        (*id_events_queue).pop();
        (*id_events_queue).push(current_id_event);
        queue_counter++;
    }
    return max_val;
}

// Overload for Index getters returning long long (e.g. getInitialTimestamp)
long long findMaxAttribute(queue<Index>* id_events_queue, long long (Index::* get_function_pointer)())
{
    if((*id_events_queue).empty()) return 0;
    Index current_id_event = (*id_events_queue).front();
    long long max_val = (current_id_event.*get_function_pointer)();
    unsigned long long queue_size = (*id_events_queue).size();
    unsigned long long queue_counter = 0;
    while (queue_counter<queue_size) {
        current_id_event = (*id_events_queue).front();
        long long v = (current_id_event.*get_function_pointer)();
        if (v>max_val) max_val = v;
        (*id_events_queue).pop();
        (*id_events_queue).push(current_id_event);
        queue_counter++;
    }
    return max_val;
}

// Find the minimum bits needed to represent a number
int findMinimumBitsNeeded(int input_int)
{
    int bits_needed=1;
    int range=2;
    while (range-1<input_int) {
        range=range*2;
        bits_needed++;
    }
    return bits_needed;
}

int findMinimumBitsNeeded(long long input_val)
{
    int bits_needed=1;
    long long range=2;
    while (range-1<input_val) {
        range=range*2;
        bits_needed++;
    }
    return bits_needed;
}

// Bucket array to check the event length distribution histogram
void eventQueueToBucket(queue<IdEvent>* id_events_queue, unsigned long long  queue_size, int* bucket_array, int bucket_array_length)
{
    // Check if queue is empty
    if((*id_events_queue).empty() || queue_size == 0)
    {
        return; // Nothing to do for empty queue
    }
    
    IdEvent current_id_event = (*id_events_queue).front();
    int queue_counter = 0;
    int current_value = 0;
    
    // Quick check of first value
    while (queue_counter<queue_size) {
        current_id_event = (*id_events_queue).front();
        //Because log2 of 0 is undefined, we use an if to add it to 0, as zero and 1 can be identified by 1 bit
        if(current_id_event.getTimestamp()==0)
            bucket_array[0]++;
        else{
            int index = floor(log2(current_id_event.getTimestamp()));
            bucket_array[index]++;
        }
        
        
        (*id_events_queue).pop();
        (*id_events_queue).push(current_id_event);
        queue_counter++;
    }
}

#endif 